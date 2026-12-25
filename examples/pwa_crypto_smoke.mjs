import fs from 'node:fs';
import assert from 'node:assert/strict';
const src=fs.readFileSync(new URL('../mobile/pwa/crypto.js',import.meta.url),'utf8');
const {openSeed,kernel}=await import('data:text/javascript;base64,'+Buffer.from(src).toString('base64'));
const pass='fictional-launch-passphrase';
for(const path of process.argv.slice(2)){
 const bytes=new Uint8Array(fs.readFileSync(path));const seed=await openSeed(bytes,pass);
 assert(kernel(seed,'Which programming language?').anchors.some(a=>a.value==='Rust'));
 await assert.rejects(()=>openSeed(bytes,'wrong-fictional-passphrase'));
 const tampered=bytes.slice();tampered[tampered.length-1]^=1;await assert.rejects(()=>openSeed(tampered,pass));
 console.log('WEBCRYPTO_OK',path);
}
