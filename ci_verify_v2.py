"""Run actual UI/overlay/memory checks on a hardware-accelerated Android emulator."""
from pathlib import Path
import json,os,re,subprocess,time,xml.etree.ElementTree as ET,hashlib,zipfile,atexit,traceback,urllib.request
from PIL import Image
src=Path(os.environ['FAITH_SOURCE_DIR']);old=Path(os.environ['FAITH_OLD_SOURCE_DIR']);out=Path(os.environ['FAITH_QA_OUTPUT']);out.mkdir(exist_ok=True)
rows=[];infrastructure=[]
def adb(*args,timeout=120,check=True):
 p=subprocess.run(['adb',*map(str,args)],capture_output=True,timeout=timeout)
 if check and p.returncode:raise RuntimeError('adb failed: '+p.stderr.decode(errors='replace')[-200:])
 return p.stdout.decode(errors='replace')
def case(name,condition,detail=None):
 row={'name':name,'passed':bool(condition)}
 if detail is not None:row['detail']=detail
 rows.append(row);(out/'verification.json').write_text(json.dumps({'passed':all(r['passed'] for r in rows),'checks':rows},indent=2));print(('PASS ' if condition else 'FAIL ')+name,flush=True)
 if not condition:raise AssertionError(name)
def shot(name):
 adb('shell','screencap','-p','/data/local/tmp/faith-v2.png');adb('pull','/data/local/tmp/faith-v2.png',out/(name+'.png'));return Image.open(out/(name+'.png')).convert('RGB')
def ui():
 adb('shell','uiautomator','dump','--compressed','/data/local/tmp/faith-v2.xml',timeout=45)
 nodes=list(ET.fromstring(adb('shell','cat','/data/local/tmp/faith-v2.xml')).iter('node'))
 if any(n.attrib.get('text')=="Quickstep isn't responding" for n in nodes):
  shot('system-launcher-anr-'+str(len(infrastructure)));infrastructure.append('Stock emulator launcher ANR; closed via visible system button')
  (out/'infrastructure.json').write_text(json.dumps(infrastructure,indent=2))
  tap(next(n.attrib for n in nodes if n.attrib.get('resource-id')=='android:id/aerr_close'));time.sleep(1)
  adb('shell','uiautomator','dump','--compressed','/data/local/tmp/faith-v2.xml',timeout=45)
  nodes=list(ET.fromstring(adb('shell','cat','/data/local/tmp/faith-v2.xml')).iter('node'))
 return nodes
def find(text=None,cls=None,tries=12):
 for _ in range(tries):
  for node in ui():
   a=node.attrib
   if (text is None or a.get('text')==text) and (cls is None or a.get('class')==cls):return a
  time.sleep(.5)
 shot('missing-control');(out/'missing-control-ui.json').write_text(json.dumps([n.attrib for n in ui()],indent=2))
 case('control '+str(text or cls),False)
def tap(a):
 n=list(map(int,re.findall(r'-?\d+',a['bounds'])));adb('shell','input','tap',(n[0]+n[2])//2,(n[1]+n[3])//2)
def launch(component):
 value=adb('shell','am','start','-W','-n',component);case('launch '+component,'Error:' not in value);time.sleep(1)
def diagnostics():
 try:
  shot('last-screen')
  (out/'runtime-log.txt').write_text(adb('logcat','-d','-t','1500',check=False))
  (out/'activities.txt').write_text(adb('shell','dumpsys','activity','activities',check=False))
 except Exception as e:print('Diagnostic collection: '+type(e).__name__)
atexit.register(diagnostics)
def probe(phase):
 text=adb('shell','am','instrument','-w','-r','-e','phase',phase,'com.screenlife.faith.tests/.SmokeInstrumentation',timeout=180)
 (out/(phase+'.txt')).write_text(text);line=next(x for x in text.splitlines() if x.startswith('INSTRUMENTATION_RESULT: report='));r=json.loads(line.split('report=',1)[1]);(out/(phase+'.json')).write_text(json.dumps(r,indent=2));case('native '+phase,r['failures']==0,r)
def fixture():
 file=src/'tests/android/java/com/screenlife/faith/tests/SmokeInstrumentation.kt';prefix=file.read_text().split('class SmokeInstrumentation:')[0]
 file.write_text(prefix+r'''class SmokeInstrumentation:Instrumentation() {
 private var phase="state"; private val rows=JSONArray(); private var failures=0
 override fun onCreate(b:Bundle?){super.onCreate(b);phase=b?.getString("phase")?:"state";start()}
 @Volatile private var speechStarts=0;@Volatile private var speechStops=0
 private fun waitFor(f:()->Boolean){val at=SystemClock.elapsedRealtime();while(!f()){check(SystemClock.elapsedRealtime()-at<45000){"Speech callback timed out"};SystemClock.sleep(100)}}
 private fun main(f:()->Unit)=runOnMainSync(f)
 private fun test(n:String,f:()->Unit){try{f();rows.put(JSONObject().put("name",n).put("passed",true))}catch(t:Throwable){failures++;rows.put(JSONObject().put("name",n).put("passed",false).put("error",t.toString()))}}
 override fun onStart(){main{World.init(targetContext)}
  when(phase){
   "seed"->{main{World.setEnabled(false);World.prefs.edit().putString("upgrade_seed","v2-existing-history").putBoolean("voice",false).commit();World.life.state.memories.add(Memory(System.currentTimeMillis(),"test","v2-upgrade-marker"));World.save();check(World.prefs.edit().putString("state",World.prefs.getString("state",null)).commit())};test("seed persisted"){check(World.prefs.getString("state","")!!.contains("v2-upgrade-marker"))}}
   "upgraded"->{test("old history immediately after signed update"){check(World.life.state.memories.any{it.text=="v2-upgrade-marker"})}}
   "state"->{
    test("old preferences survived signed update"){check(World.prefs.getString("upgrade_seed","")=="v2-existing-history")}
    test("old history survived signed update"){check(World.life.state.memories.any{it.text=="v2-upgrade-marker"})}
    test("actual tap persisted"){check(World.life.state.memories.any{it.kind=="touch" && it.text=="tap"})}
    test("actual drag persisted"){check(World.life.state.memories.any{it.kind=="touch" && it.text=="drag"})}
    test("actual hold persisted"){check(World.life.state.memories.any{it.kind=="touch" && it.text=="long"})}
    test("actual chat reply persisted"){check(World.life.state.memories.any{it.kind=="faith" && it.text.contains("QA")})}
    test("authorized context observed"){check(World.life.state.memories.any{it.kind=="observation"})}
    test("renderer reported actual geometry"){val r=JSONObject(World.prefs.getString("renderer_report","{}")!!);check(r.getInt("bones")>=23);check(r.getJSONArray("morphNames").length()>=10);check(r.getInt("drawCalls")>0);check(r.getInt("triangles")>0);check(r.getJSONArray("errors").length()==0)}
    test("OFF persisted"){check(!World.enabled)}
    test("OFF freezes needs"){val e=World.life.state.energy;main{World.life.tick(System.currentTimeMillis()+3600000)};check(e==World.life.state.energy)}
    test("OFF stops observation and capture"){check(!ProjectionService.active);check((ContextAccessibility.instance?.serviceInfo?.eventTypes?:0)==0)}
   }
   "voice"->{
    val listener=object:BroadcastReceiver(){override fun onReceive(c:Context,i:Intent){if(i.getBooleanExtra("speaking",false))speechStarts++ else speechStops++}}
    main{targetContext.registerReceiver(listener,IntentFilter("com.screenlife.faith.SPEECH"),Context.RECEIVER_NOT_EXPORTED)}
    test("first reply waits for actual TTS startup and completes"){
     main{World.setEnabled(false);World.prefs.edit().putBoolean("voice",true).commit();World.setEnabled(true);World.say("Balance keeps you standing.")}
     waitFor{World.lastSpeechStatus=="done"||World.lastSpeechStatus=="error"};check(World.lastSpeechStatus=="done");check(speechStarts>0 && speechStops>0)
    }
    test("master OFF cancels speech and late starts"){
     main{World.say("Stay ready. ".repeat(40))};SystemClock.sleep(300);main{World.setEnabled(false)};val starts=speechStarts;SystemClock.sleep(700);check(!World.enabled && World.lastSpeechStatus=="paused");check(speechStarts==starts)
    }
    main{targetContext.unregisterReceiver(listener);World.prefs.edit().putBoolean("voice",false).commit()}
   }
   "resume"->{test("history survives restart"){check(World.life.state.memories.any{it.text=="v2-upgrade-marker"})};test("OFF survives restart"){check(!World.enabled)}}
  }
  val r=JSONObject().put("phase",phase).put("count",rows.length()).put("failures",failures).put("tests",rows).put("renderer",World.prefs.getString("renderer_report","{}")).put("memories",World.prefs.getString("state","{}")).put("recovery",World.prefs.getString("last_error",""));finish(if(failures==0) Activity.RESULT_OK else Activity.RESULT_CANCELED,Bundle().apply{putString("report",r.toString())})
 }
}
''')
fixture()
private_log=Path(os.environ['RUNNER_TEMP'])/'faith-build-v2.log'
for root,args in [(old,[]),(src,['--tests'])]:
 with private_log.open('w') as f:p=subprocess.run(['python3',str(root/'tools/build.py'),*args],stdout=f,stderr=subprocess.STDOUT)
 if p.returncode:
  for line in private_log.read_text().splitlines():
   m=re.search(r'([A-Za-z0-9_]+\.kt:\d+:\d+: error:.{0,180})',line)
   if m:print(m.group(1))
  raise RuntimeError('Private native build failed; compiler source remains private')
current=next(p for p in (src/'dist').glob('Faith-*.apk') if p.name!='Faith-Tests.apk');previous=old/'dist/Faith-0.1.0.apk'
hashes={}
with zipfile.ZipFile(current) as z:
 for n in z.namelist():
  if not n.startswith('META-INF/'):hashes[n]=hashlib.sha256(z.read(n)).hexdigest()
(out/'payload-hashes.json').write_text(json.dumps(hashes,indent=2))
case('install old release','Success' in adb('install','--no-incremental','-r',previous));case('install native fixture','Success' in adb('install','--no-incremental','-r',src/'dist/Faith-Tests.apk'));probe('seed')
case('in-place signed update','Success' in adb('install','--no-incremental','-r',current));probe('upgraded')
for args in [('shell','input','keyevent','224'),('shell','wm','dismiss-keyguard'),('shell','locksettings','set-disabled','true'),('shell','appops','set','com.screenlife.faith','SYSTEM_ALERT_WINDOW','allow'),('shell','pm','grant','com.screenlife.faith','android.permission.POST_NOTIFICATIONS'),('shell','settings','put','secure','enabled_accessibility_services','com.screenlife.faith/com.screenlife.faith.ContextAccessibility'),('shell','settings','put','secure','accessibility_enabled','1')]:adb(*args)
adb('logcat','-c');launch('com.screenlife.faith/.MainActivity');power=find(cls='android.widget.Switch');case('starts OFF',power.get('checked')=='false');tap(power);time.sleep(12)
case('foreground companion active','isForeground=true' in adb('shell','dumpsys','activity','services','com.screenlife.faith'))
launch('com.screenlife.faith.tests/.Playground');time.sleep(8);button=find(text='UNDERLAY TAPS 0');image=shot('overlay-over-app')
w,h=image.size;d=int(re.findall(r'\d+',adb('shell','wm','density'))[-1])/160;x=int(w-150*d);y=int(h-340*d)
pixels=list(image.crop((x,int(y+30*d),min(w,int(x+140*d)),min(h,int(y+220*d)))).getdata());teal=sum(abs(r-36)<5 and abs(g-100)<5 and abs(b-106)<5 for r,g,b in pixels)
case('transparent overlay surroundings',teal>len(pixels)*.1);case('opaque textured figure rendered',len(pixels)-teal>len(pixels)*.05)
tap(button);case('underlying app receives taps',find(text='UNDERLAY TAPS 1') is not None)
cx=int(w-80*d);cy=int(h-210*d);adb('shell','input','tap',cx,cy);time.sleep(.5);adb('shell','input','swipe',cx,cy,cx-80,cy-80,'450');time.sleep(.5);adb('shell','input','swipe',cx-80,cy-80,cx-80,cy-80,'1100')
case('hold opens Chat',find(text='A conversation. Not a command line.') is not None);tap(find(cls='android.widget.EditText'));adb('shell','input','text','My%sname%sis%sQA');adb('shell','input','keyevent','4');tap(find(text='Send'));time.sleep(2);shot('chat')
tap(find(cls='android.widget.Switch'));time.sleep(2);case('OFF stops foreground companion','isForeground=true' not in adb('shell','dumpsys','activity','services','com.screenlife.faith'))
launch('com.screenlife.faith.tests/.Playground');image=shot('overlay-off');pixels=list(image.crop((x,int(y+30*d),min(w,int(x+140*d)),min(h,int(y+220*d)))).getdata());teal=sum(abs(r-36)<5 and abs(g-100)<5 and abs(b-106)<5 for r,g,b in pixels);case('OFF hides figure',teal>len(pixels)*.98)
probe('state');adb('shell','am','force-stop','com.screenlife.faith');probe('resume')
engine=Path(os.environ['RUNNER_TEMP'])/'faith-test-voice.apk'
with urllib.request.urlopen('https://github.com/espeak-ng/espeak-ng/releases/download/1.52.0/espeak-1.52.0-signed.apk',timeout=60) as response:engine.write_bytes(response.read(12000001))
case('test voice dependency checksum',hashlib.sha256(engine.read_bytes()).hexdigest()=='741b46abf84d843f9b0cce80136f60ffee9b9fe591601b9701aa2a9ff99c9ddf')
case('install test voice engine','Success' in adb('install','--no-incremental','-r',engine));engine.unlink();adb('shell','settings','put','secure','tts_default_synth','com.reecedunn.espeak');launch('com.reecedunn.espeak/.DownloadVoiceData');time.sleep(3);adb('shell','am','force-stop','com.screenlife.faith');probe('voice')
crashes=adb('logcat','-d','-s','AndroidRuntime:E');(out/'crashes.txt').write_text(crashes);case('no app fatal exception','FATAL EXCEPTION' not in crashes)
print('VERIFIED actual Android runtime',len(rows),'top-level checks',flush=True)
