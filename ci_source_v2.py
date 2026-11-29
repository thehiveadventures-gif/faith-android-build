"""Acquire exact old/current private snapshots before five-minute links expire."""
from pathlib import Path,PurePosixPath
import os,re,urllib.request,zipfile,io
base=Path(os.environ['RUNNER_TEMP'])/'faith-source-v2';base.mkdir(mode=0o700,exist_ok=True)
resolved={}
for kind,key in [('current','FAITH_SOURCE'),('old','FAITH_OLD_SOURCE')]:
 revision=os.environ[key+'_REVISION'];url=os.environ[key+'_ARCHIVE_URL']
 if not re.fullmatch('[a-f0-9]{40}',revision) or not url.startswith('https://codeload.github.com/'):raise SystemExit('Invalid source reference')
 try:
  with urllib.request.urlopen(url,timeout=60) as response:data=response.read(45_000_001)
  if len(data)>45_000_000:raise ValueError('Source archive exceeds budget')
  with zipfile.ZipFile(io.BytesIO(data)) as z:
   prefixes={PurePosixPath(x.filename).parts[0] for x in z.infolist() if x.filename}
   if len(prefixes)!=1:raise ValueError('Multiple archive roots')
   prefix=prefixes.pop()
   if not any(prefix.endswith('-'+s) for s in [revision,revision[:7]]):raise ValueError('Wrong source revision')
   for entry in z.infolist():
    p=PurePosixPath(entry.filename)
    if p.is_absolute() or '..' in p.parts or ((entry.external_attr>>16)&0o170000)==0o120000:raise ValueError('Unsafe archive entry')
   dest=base/kind;dest.mkdir(mode=0o700,exist_ok=True);z.extractall(dest)
  resolved[kind]=dest/prefix
 except Exception:raise SystemExit('Source download failed; refresh the short-lived archive links.') from None
qa=Path(os.environ['RUNNER_TEMP'])/'faith-qa-v2';qa.mkdir(exist_ok=True)
with Path(os.environ['GITHUB_ENV']).open('a') as env:
 env.write('FAITH_SOURCE_DIR='+str(resolved['current'])+'\nFAITH_OLD_SOURCE_DIR='+str(resolved['old'])+'\nFAITH_QA_OUTPUT='+str(qa)+'\n')
print('Both exact private revisions prepared. Archive URLs and source stay private.')
