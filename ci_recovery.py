"""Free Android verification; source and compiler output stay in ephemeral private paths."""
from pathlib import Path
import base64,datetime,hashlib,http.server,json,os,re,secrets,shutil,subprocess,sys,threading,time,urllib.request,zipfile
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding,rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import pkcs12
STEP=sys.argv[1];TMP=Path(os.environ['RUNNER_TEMP']);OUT=Path(os.environ.get('FAITH_QA_OUTPUT',TMP/'faith-qa-v2'));OUT.mkdir(exist_ok=True)
SRC=Path(os.environ.get('FAITH_SOURCE_DIR',TMP/'missing-source'));OLD=Path(os.environ.get('FAITH_OLD_SOURCE_DIR',TMP/'missing-old'))
def release_apk(root):
 version=re.search(r'versionName\s*=\s*"([0-9.]+)"',(root/'app/build.gradle.kts').read_text()).group(1)
 artifact=root/'dist'/('Faith-'+version+'.apk')
 if not artifact.is_file():raise RuntimeError('Expected built release APK is missing: '+artifact.name)
 return artifact
def preserve_build_diagnostics():
 import xml.etree.ElementTree as ET
 findings=[]
 lint=SRC/'app/build/reports/lint-results-release.xml'
 if lint.is_file():
  for issue in ET.parse(lint).getroot().findall('issue'):
   if issue.attrib.get('severity') not in ['Error','Fatal']:continue
   location=issue.find('location');findings.append({'kind':'lint','id':issue.attrib.get('id'),'message':issue.attrib.get('message','')[:700],'file':Path(location.attrib.get('file','')).name if location is not None else '', 'line':location.attrib.get('line') if location is not None else None})
 for path in (SRC/'app/build/test-results/testReleaseUnitTest').glob('TEST-*.xml'):
  for case in ET.parse(path).getroot().findall('testcase'):
   failure=case.find('failure')
   if failure is not None:findings.append({'kind':'unit','name':case.attrib.get('name'),'message':failure.attrib.get('message','')[:700]})
 if findings:(OUT/'build-findings.json').write_text(json.dumps({'findings':findings},indent=2))
def private_run(args,cwd=None):
 with (TMP/'faith-private-build.log').open('a') as log:
  p=subprocess.run(args,cwd=cwd,stdout=log,stderr=subprocess.STDOUT)
 if p.returncode:
  preserve_build_diagnostics()
  import re
  lines=(TMP/'faith-private-build.log').read_text(errors='replace').splitlines()
  errors=[line for line in lines if re.match(r'^[A-Za-z]+(?:Error|Exception):',line) or line.startswith('e: ')]
  sanitized=[re.sub(r'/(?:[^/\s\"\']+/)+([^/\s\"\']+)',r'\1',re.sub(r'https?://\S+','[URL omitted]',line))[:500] for line in errors]
  if sanitized:(OUT/'compiler-diagnostics.json').write_text(json.dumps({'errors':sanitized[-30:]},indent=2))
  summary=errors[-1] if errors else 'Process exit '+str(p.returncode)
  summary=re.sub(r'https?://\S+','[URL omitted]',summary)
  summary=re.sub(r'/(?:[^/\s\"\']+/)+([^/\s\"\']+)',r'\1',summary)
  (OUT/'preparation-failure.json').write_text(json.dumps({'process':Path(str(args[0])).name,'error':summary[:300]}))
  raise RuntimeError('Private preparation/build failed: '+summary[:300])
def payload(path):
 with zipfile.ZipFile(path) as z:return {n:hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist() if not n.startswith('META-INF/')}
if STEP=='prepare':
 signing=TMP/'faith-recovery-test-signing';signing.mkdir(mode=0o700,exist_ok=True);password=secrets.token_urlsafe(30).encode();key=rsa.generate_private_key(public_exponent=65537,key_size=2048);name=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,'Disposable Faith Android Test')]);now=datetime.datetime.now(datetime.timezone.utc)
 cert=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(days=1)).not_valid_after(now+datetime.timedelta(days=2)).sign(key,hashes.SHA256())
 (signing/'faith-release.p12').write_bytes(pkcs12.serialize_key_and_certificates(b'faith-release',key,cert,None,serialization.BestAvailableEncryption(password)));(signing/'password.txt').write_bytes(password)
 os.environ.update(FAITH_SIGNING_DIR=str(signing),ANDROID_SDK_ROOT=os.environ['ANDROID_HOME'])
 with Path(os.environ['GITHUB_ENV']).open('a') as env:env.write('FAITH_SIGNING_DIR='+str(signing)+'\nANDROID_SDK_ROOT='+os.environ['ANDROID_HOME']+'\n')
 private_run(['python3','tools/prepare_voice.py'],SRC)
 private_run(['python3','tools/prepare_senses.py'],SRC)
 # Export is before optional preview rendering. Skip CPU renders; export inputs and native code are unchanged.
 generator=SRC/'model-lab/tools/generate_character.py';generator.write_text(generator.read_text().replace('bpy.ops.render.render(write_still=True)','None'))
 blender=TMP/'blender-4.3.2-linux-x64/blender'
 blender_python=next((blender.parent/'4.3/python/bin').glob('python3*'))
 private_run([str(blender_python),'-m','ensurepip'])
 private_run([str(blender_python),'-m','pip','install','pillow'])
 for profile in ['mara','faith']:private_run([str(blender),'-b','--python-exit-code','1','--python',str(SRC/'model-lab/tools/generate_character.py'),'--',str(SRC/'model-lab/profiles'/(profile+'.json'))],SRC)
 private_run(['python3','model-lab/tools/build_valery.py'],SRC)
 (OLD.parent/'toolchain').symlink_to(SRC.parent/'toolchain',target_is_directory=True)
 for asset in ['faith.glb','mara.glb','faith-study.glb']:shutil.copyfile(SRC/'model-lab/assets'/asset,OLD/'model-lab/assets'/asset)
 private_run(['python3','tools/build.py'],OLD);private_run(['python3','tools/build.py','--tests'],SRC)
 private_run([str(SRC.parent/'toolchain/gradle-8.14.3/bin/gradle'),'--no-daemon','--console=plain',':app:lintRelease',':app:testReleaseUnitTest'],SRC)
 import xml.etree.ElementTree as ET
 counts={}
 unit=[]
 for path in (SRC/'app/build/test-results/testReleaseUnitTest').glob('TEST-*.xml'):
  root=ET.parse(path).getroot();unit.append({'suite':root.attrib['name'],'tests':int(root.attrib['tests']),'failures':int(root.attrib['failures']),'errors':int(root.attrib['errors'])})
 assert sum(v['tests'] for v in unit)>=10 and all(v['failures']==0 and v['errors']==0 for v in unit),'Local personality regression failed'
 (OUT/'personality-unit-tests.json').write_text(json.dumps({'passed':True,'suites':unit},indent=2))
 for issue in ET.parse(SRC/'app/build/reports/lint-results-release.xml').getroot().findall('issue'):
  severity=issue.attrib['severity'];counts[severity]=counts.get(severity,0)+1
 (OUT/'build-lint.json').write_text(json.dumps({'buildSuccessful':True,'lintPassed':not counts.get('Error',0) and not counts.get('Fatal',0),'issuesBySeverity':counts,'sourceRevision':SRC.name[-40:]},indent=2))
 (OUT/'payload-hashes.json').write_text(json.dumps(payload(release_apk(SRC)),indent=2))
 print('Exact candidate native sources and equivalent previous-release upgrade baseline built with disposable test signing. Production key is absent.')
elif STEP=='verify':
 requests=[];slow_started=threading.Event();slow_gate=threading.Event();slow_finished=threading.Event()
 class Fixture(http.server.BaseHTTPRequestHandler):
  def log_message(self,*args):pass
  def do_GET(self):
   if self.path=='/qa/slow-status':
    self.send_response(200);self.end_headers();self.wfile.write(('waiting' if slow_started.is_set() else 'not started').encode());return
   if self.path=='/qa/release-slow':
    slow_gate.set();done=slow_finished.wait(10)
    self.send_response(200 if done else 504);self.end_headers();self.wfile.write(('released' if done else 'reply not attempted').encode());return
   self.send_response(404);self.end_headers()
  def do_POST(self):
   body=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))))
   images=[p['image_url']['url'] for m in body.get('messages',[]) if isinstance(m.get('content'),list) for p in m['content'] if p.get('type')=='image_url']
   requests.append({'path':self.path,'images':len(images),'imageHashes':[hashlib.sha256(i.encode()).hexdigest() for i in images]})
   held=self.path.startswith('/slow/')
   if held:slow_started.set();slow_gate.wait(30)
   fail=self.path.startswith('/fail/')
   answer={'error':{'message':'fixture unauthorized'}} if fail else {'model':'fixture-vision','choices':[{'message':{'content':'I see a teal article screen with a score of 4 and level 1.'}}]}
   try:
    self.send_response(401 if fail else 200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps(answer).encode())
   except (BrokenPipeError,ConnectionResetError):pass
   finally:
    if held:slow_finished.set()
 server=http.server.ThreadingHTTPServer(('0.0.0.0',8899),Fixture);threading.Thread(target=server.serve_forever,daemon=True).start();checks=[]
 def record(name,passed):
  checks.append({'name':name,'passed':bool(passed)});(OUT/'verification.json').write_text(json.dumps({'passed':bool(checks) and all(c['passed'] for c in checks),'checks':checks},indent=2));print(('PASS ' if passed else 'FAIL ')+name,flush=True)
 def adb(*args,timeout=120):
  r=subprocess.run(['adb',*map(str,args)],capture_output=True,text=True,timeout=timeout)
  if r.returncode:
   detail=re.sub(r'https?://\S+','[URL omitted]',(r.stdout+'\n'+r.stderr).strip())
   detail=re.sub(r'/(?:[^/\s\"\']+/)+([^/\s\"\']+)',r'\1',detail)[:1800]
   (OUT/'adb-failure.json').write_text(json.dumps({'operation':[str(x) for x in args[:2]],'exitCode':r.returncode,'detail':detail},indent=2))
   raise RuntimeError('ADB operation failed: '+str(args[:2])+' '+detail[:700])
  return r.stdout
 def phase(name):
  text=adb('shell','am','instrument','-w','-e','phase',name,'-e','endpoint','http://10.0.2.2:8899','com.screenlife.faith.tests/com.screenlife.faith.tests.SmokeInstrumentation',timeout=600)
  (OUT/(name+'.txt')).write_text(text);lines=[line for line in text.splitlines() if line.startswith('INSTRUMENTATION_RESULT: report=')]
  if not lines:record('native '+name,False);raise RuntimeError('No native report for '+name)
  report=json.loads(lines[-1].split('report=',1)[1]);(OUT/(name+'.json')).write_text(json.dumps(report,indent=2));record('native '+name,report['count']>0 and report['failures']==0)
  if report['failures']:raise RuntimeError('Native '+name+' assertions failed')
 try:
  record('install previous release upgrade baseline','Success' in adb('install','--no-incremental','-r',release_apk(OLD)))
  record('install native checks','Success' in adb('install','--no-incremental','-r','-t',SRC/'dist/Faith-Tests.apk'));phase('seed')
  record('signed in-place previous release to candidate upgrade','Success' in adb('install','--no-incremental','-r',release_apk(SRC)))
  for args in [('shell','wm','dismiss-keyguard'),('shell','locksettings','set-disabled','true'),('shell','appops','set','com.screenlife.faith','SYSTEM_ALERT_WINDOW','allow'),('shell','pm','grant','com.screenlife.faith','android.permission.POST_NOTIFICATIONS'),('shell','pm','grant','com.screenlife.faith','android.permission.RECORD_AUDIO'),('shell','pm','grant','com.screenlife.faith','android.permission.READ_PHONE_STATE'),('shell','settings','put','secure','enabled_accessibility_services','com.screenlife.faith/com.screenlife.faith.ContextAccessibility'),('shell','settings','put','secure','accessibility_enabled','1')]:adb(*args)
  failed_phases=[]
  for name in ['voice','main','resume','phone','recovery']+(['avatar'] if int(re.search(r'versionCode\s*=\s*(\d+)',(SRC/'app/build.gradle.kts').read_text()).group(1))>=7 else [])+['autonomy','resume']:
   adb('shell','am','force-stop','com.screenlife.faith')
   # Native main/autonomy fixtures bind accessibility after am instrument restarts the target.
   if name=='avatar':
    adb('shell','pm','grant','com.screenlife.faith.tests','android.permission.RECORD_AUDIO')
    control=adb('shell','am','broadcast','--include-stopped-packages','-n','com.screenlife.faith.tests/com.screenlife.faith.tests.VoiceFixtureControl','--ez','enabled','true')
    if 'result=1' not in control:raise RuntimeError('Synthetic recognizer controller did not enable its own service: '+control[:700])
   try:phase(name)
   except Exception:failed_phases.append(name)
   finally:
    if name=='avatar':adb('shell','am','broadcast','--include-stopped-packages','-n','com.screenlife.faith.tests/com.screenlife.faith.tests.VoiceFixtureControl','--ez','enabled','false')
  if failed_phases:raise RuntimeError('Native phases failed: '+','.join(failed_phases))
  crashes=adb('logcat','-d','-s','AndroidRuntime:E');record('no app fatal exception','FATAL EXCEPTION' not in crashes)
 except Exception as error:
  space=subprocess.run(['adb','shell','df','-k','/data'],capture_output=True,text=True,timeout=30)
  (OUT/'emulator-disk.txt').write_text(space.stdout[:3000])
  record('complete Android gate',False);(OUT/'failure.json').write_text(json.dumps({'error':str(error)}));raise
 finally:
  (OUT/'model-requests.json').write_text(json.dumps(requests,indent=2))
  try:
   crash=adb('logcat','-d','-b','crash')
   safe=[line[:1000] for line in crash.splitlines() if any(word in line for word in ['Abort message:','signal ','Cmdline:','JNI DETECTED ERROR','libwebviewchromium.so'])]
   (OUT/'native-crashes.json').write_text(json.dumps({'lines':safe},indent=2))
  except Exception:pass
  server.shutdown()
elif STEP=='encrypt':
 assert json.loads((OUT/'verification.json').read_text())['passed']
 data=(release_apk(SRC)).read_bytes();key=secrets.token_bytes(32);nonce=secrets.token_bytes(12);public=serialization.load_pem_public_key(Path('delivery-public.pem').read_bytes());wrapped=public.encrypt(key,padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None));header={'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'nonce':base64.b64encode(nonce).decode(),'wrapped_key':base64.b64encode(wrapped).decode()};Path('faith-tested-apk.bin').write_bytes(b'FMLAPK1\n'+json.dumps(header,separators=(',',':')).encode()+b'\n'+AESGCM(key).encrypt(nonce,data,None));(OUT/'tested-apk.json').write_text(json.dumps({'sha256':header['sha256'],'bytes':len(data),'productionSigningKeyOnRunner':False},indent=2))
elif STEP=='report':
 (OUT/'source.json').write_text(json.dumps({'source_revision':os.environ['SOURCE_REVISION'],'physicalDeviceTested':False,'additionalExpenditure':0,'assetPreviewRendersSkipped':True,'oldBaselineRebuiltWithCandidateGeometry':True},indent=2))
 with zipfile.ZipFile('faith-recovery-qa.zip','w',zipfile.ZIP_DEFLATED) as z:
  for p in OUT.iterdir():
   if p.suffix in ['.json','.txt']:z.write(p,p.name)
