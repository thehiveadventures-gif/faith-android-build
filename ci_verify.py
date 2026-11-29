#!/usr/bin/env python3
"""Exercise actual Android UI and persisted state; outputs only safe test fixtures."""
import importlib.util,json,os,re,subprocess,sys,time,xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image
src=Path(sys.argv[1]).resolve();out=Path(os.environ.get('FAITH_QA_OUTPUT',src/'qa-output'));out.mkdir(parents=True,exist_ok=True)
results=[]
def adb(*args,timeout=120):
 p=subprocess.run(['adb',*map(str,args)],capture_output=True,timeout=timeout)
 if p.returncode:raise RuntimeError('adb command failed: '+p.stderr.decode(errors='replace')[-300:])
 return p.stdout.decode(errors='replace')
def case(name,condition):
 assert condition,name
 results.append({'name':name,'passed':True});print('PASS',name,flush=True)
def shot(name):
 adb('shell','screencap','-p','/data/local/tmp/faith.png');adb('pull','/data/local/tmp/faith.png',out/(name+'.png'))
 return Image.open(out/(name+'.png')).convert('RGB')
def ui():
 adb('shell','uiautomator','dump','--compressed','/data/local/tmp/faith.xml',timeout=45)
 return list(ET.fromstring(adb('shell','cat','/data/local/tmp/faith.xml')).iter('node'))
def find(text=None,cls=None,tries=4):
 for _ in range(tries):
  for n in ui():
   a=n.attrib
   if (text is None or a.get('text')==text) and (cls is None or a.get('class')==cls):return a
  time.sleep(1)
 raise AssertionError('Control missing: '+str(text or cls))
def tapnode(a):
 n=list(map(int,re.findall(r'-?\d+',a['bounds'])));adb('shell','input','tap',(n[0]+n[2])//2,(n[1]+n[3])//2)
def launch(component):
 v=adb('shell','am','start','-W','-n',component);assert 'Error:' not in v,v
 time.sleep(1)
def probe(phase):
 v=adb('shell','am','instrument','-w','-r','-e','phase',phase,'com.screenlife.faith.tests/.SmokeInstrumentation')
 (out/(phase+'.txt')).write_text(v)
 line=next(x for x in v.splitlines() if x.startswith('INSTRUMENTATION_RESULT: report='))
 r=json.loads(line.split('report=',1)[1]);(out/(phase+'.json')).write_text(json.dumps(r,indent=2));case('native '+phase+' checks',r['failures']==0 and r['count']>0)
# Replace only the QA fixture, leaving every app byte/source unchanged.
p=src/'tests/android/java/com/screenlife/faith/tests/SmokeInstrumentation.kt';prefix=p.read_text().split('class SmokeInstrumentation:')[0]
p.write_text(prefix+r'''class SmokeInstrumentation:Instrumentation() {
 private var phase="interactions"; private val rows=JSONArray(); private var failures=0
 override fun onCreate(b:Bundle?){super.onCreate(b);phase=b?.getString("phase")?:"interactions";start()}
 private fun main(f:()->Unit)=runOnMainSync(f)
 private fun test(n:String,f:()->Unit){try{f();rows.put(JSONObject().put("name",n).put("passed",true))}catch(t:Throwable){failures++;rows.put(JSONObject().put("name",n).put("passed",false).put("error",t.toString()))}}
 private fun waitFor(f:()->Boolean){val s=SystemClock.elapsedRealtime();while(!f()){check(SystemClock.elapsedRealtime()-s<45000);SystemClock.sleep(200)}}
 override fun onStart(){main{World.init(targetContext)}
  when(phase){
   "interactions"->{
    test("tap remembered"){check(World.life.state.memories.any{it.kind=="touch" && it.text=="tap"})}
    test("drag remembered"){check(World.life.state.memories.any{it.kind=="touch" && it.text=="drag"})}
    test("hold remembered"){check(World.life.state.memories.any{it.kind=="touch" && it.text=="long"})}
    test("actual text conversation persisted"){check(World.life.state.memories.any{it.kind=="faith" && it.text.contains("QA")})}
    test("authorized screen context observed"){check(World.life.state.memories.any{it.kind=="observation" && it.text.contains("games")})}
    test("master OFF persisted"){check(!World.enabled)}
    test("OFF freezes simulated needs"){val e=World.life.state.energy;main{World.life.tick(System.currentTimeMillis()+3600000)};check(e==World.life.state.energy)}
   }
   "resume"->{test("memory survives process restart"){check(World.life.state.memories.any{it.kind=="faith" && it.text.contains("QA")})};test("OFF survives process restart"){check(!World.enabled)}}
   "voice"->{
    test("Android TTS completes actual spoken reply"){main{World.prefs.edit().putBoolean("voice",true).apply();World.setEnabled(true);World.initVoice()};waitFor{World.voiceStatus().contains("ready")};main{World.say("Balance keeps you standing.")};waitFor{World.lastSpeechStatus=="done" || World.lastSpeechStatus=="error"};check(World.lastSpeechStatus=="done")}
    test("OFF stops speech"){main{World.setEnabled(false)};check(World.lastSpeechStatus=="paused")}
   }
  }
  val r=JSONObject().put("phase",phase).put("count",rows.length()).put("failures",failures).put("tests",rows)
  finish(if(failures==0) Activity.RESULT_OK else Activity.RESULT_CANCELED,Bundle().apply{putString("report",r.toString())})
 }
}
''')
spec=importlib.util.spec_from_file_location('faith_build',src/'tools/build.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);m.package(True)
for name in ['Faith-0.1.0.apk','Faith-Tests.apk']:case('install '+name,'Success' in adb('install','--no-incremental','-r',src/'dist'/name))
adb('shell','input','keyevent','224');adb('shell','wm','dismiss-keyguard')
adb('shell','appops','set','com.screenlife.faith','SYSTEM_ALERT_WINDOW','allow');adb('shell','pm','grant','com.screenlife.faith','android.permission.POST_NOTIFICATIONS')
adb('shell','settings','put','secure','enabled_accessibility_services','com.screenlife.faith/com.screenlife.faith.ContextAccessibility');adb('shell','settings','put','secure','accessibility_enabled','1')
adb('shell','logcat','-c')
launch('com.screenlife.faith/.MainActivity');power=find(cls='android.widget.Switch');case('starts OFF',power.get('checked')=='false');tapnode(power);time.sleep(2)
case('foreground companion active','isForeground=true' in adb('shell','dumpsys','activity','services','com.screenlife.faith'))
launch('com.screenlife.faith.tests/.Playground');time.sleep(3)
button=find(text='UNDERLAY TAPS 0');image=shot('overlay-over-app')
size=adb('shell','wm','size');w,h=map(int,re.findall(r'(\d+)x(\d+)',size)[-1]);density=int(re.findall(r'\d+',adb('shell','wm','density'))[-1]);d=density/160
x=int(w-150*d);y=int(h-340*d);crop=image.crop((x,int(y+30*d),min(w,int(x+140*d)),min(h,int(y+220*d))))
pixels=list(crop.getdata());teal=sum(abs(r-36)<5 and abs(g-100)<5 and abs(b-106)<5 for r,g,b in pixels)
case('transparent surrounding overlay',teal>len(pixels)*.1);case('opaque character rendered',len(pixels)-teal>len(pixels)*.05)
tapnode(button);case('underlying app receives taps',find(text='UNDERLAY TAPS 1') is not None)
cx=int(w-80*d);cy=int(h-210*d);adb('shell','input','tap',cx,cy)
adb('shell','input','swipe',cx,cy,cx-80,cy-80,'450');time.sleep(.5)
adb('shell','input','swipe',cx-80,cy-80,cx-80,cy-80,'1100');time.sleep(1)
case('hold opens chat',find(text='A conversation. Not a command line.') is not None)
edit=find(cls='android.widget.EditText');tapnode(edit);adb('shell','input','text','My%sname%sis%sQA');adb('shell','input','keyevent','4')
for _ in range(4):
 try:send=find(text='Send',tries=1);break
 except AssertionError:adb('shell','input','swipe','150','1400','150','700','300')
tapnode(send);time.sleep(1);shot('text-conversation')
memory=adb('shell','dumpsys','meminfo','com.screenlife.faith');pss=re.search(r'TOTAL PSS:\s*(\d+)',memory)
(out/'performance.json').write_text(json.dumps({'total_pss_kb':int(pss.group(1)) if pss else None,'mesh_triangles':44028,'bones':23,'requested_render_cap_fps':24,'achieved_fps_measured':False,'physical_device_battery_measured':False},indent=2))
power=find(cls='android.widget.Switch');tapnode(power);time.sleep(2)
case('OFF stops foreground companion','isForeground=true' not in adb('shell','dumpsys','activity','services','com.screenlife.faith'))
launch('com.screenlife.faith.tests/.Playground');off=shot('overlay-off');pix=list(off.crop((x,int(y+30*d),min(w,int(x+140*d)),min(h,int(y+220*d)))).getdata());flat=sum(abs(r-36)<5 and abs(g-100)<5 and abs(b-106)<5 for r,g,b in pix);case('OFF hides character',flat>len(pix)*.98)
probe('interactions');adb('shell','am','force-stop','com.screenlife.faith');probe('resume')
# Public upstream offline voice engine is a test dependency, not bundled in the app.
import hashlib,urllib.request
engine=out/'tts.apk';urllib.request.urlretrieve('https://github.com/espeak-ng/espeak-ng/releases/download/1.52.0/espeak-1.52.0-signed.apk',engine)
assert hashlib.sha256(engine.read_bytes()).hexdigest()=='741b46abf84d843f9b0cce80136f60ffee9b9fe591601b9701aa2a9ff99c9ddf'
adb('install','--no-incremental','-r',engine);engine.unlink();adb('shell','settings','put','secure','tts_default_synth','com.reecedunn.espeak');launch('com.reecedunn.espeak/.DownloadVoiceData');time.sleep(3);adb('shell','am','force-stop','com.screenlife.faith');probe('voice')
crashes=adb('logcat','-d','-s','AndroidRuntime:E');(out/'crashes.txt').write_text(crashes);case('no application crash','FATAL EXCEPTION' not in crashes)
(out/'verification.json').write_text(json.dumps({'passed':True,'device':'Android API35 x86_64 emulator','checks':results,'source_files_changed':'QA fixture only; app unchanged','physical_device_tested':False},indent=2))
print('VERIFIED',len(results),'runtime checks',flush=True)
