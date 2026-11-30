"""Preserve the actual tested APK without publishing model assets or signing keys."""
from pathlib import Path
import os,json,base64,hashlib,secrets
from cryptography.hazmat.primitives import serialization,hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

src=Path(os.environ['FAITH_SOURCE_DIR']);out=Path(os.environ['FAITH_QA_OUTPUT'])
assert json.loads((out/'verification.json').read_text())['passed'],'APK runtime verification did not pass'
apk=src/'dist/Faith-0.3.0.apk';data=apk.read_bytes();key=secrets.token_bytes(32);nonce=secrets.token_bytes(12)
public=serialization.load_pem_public_key(Path('delivery-public.pem').read_bytes())
wrapped=public.encrypt(key,padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
header={'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'nonce':base64.b64encode(nonce).decode(),'wrapped_key':base64.b64encode(wrapped).decode()}
Path('faith-tested-apk.bin').write_bytes(b'FMLAPK1\n'+json.dumps(header,separators=(',',':')).encode()+b'\n'+AESGCM(key).encrypt(nonce,data,None))
(out/'tested-apk.json').write_text(json.dumps({'sha256':header['sha256'],'bytes':len(data),'private_model_assets_encrypted':True,'production_signing_key_on_runner':False},indent=2))
print('Preserved the runtime-tested APK using public-key encryption. Production signing identity remains private.')
