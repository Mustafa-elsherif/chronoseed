"""Decode the actual printed terminal half-block QR, using a fictional capability."""
import io
import cv2
import numpy as np
from chronoseed.sync.client import print_pair_qr,pair_link
p={'relay':'https://chronoseed-relay.onrender.com','action':'pull','token':'x'*43,'expires_in':900}
out=io.StringIO();print_pair_qr(p,out)
rows=out.getvalue().splitlines()[1:]
# Inverted terminal: foreground white, background black.
mapping={'█':(255,255),'▄':(0,255),'▀':(255,0),'\xa0':(0,0),' ':(0,0)}
pixels=[]
for line in rows:
    pixels.extend([[mapping[c][i] for c in line] for i in (0,1)])
img=np.repeat(np.repeat(np.asarray(pixels,dtype=np.uint8),8,axis=0),8,axis=1)
value,points,_=cv2.QRCodeDetector().detectAndDecode(img)
assert value==pair_link(p),(value,points)
print('TERMINAL_QR_DECODE_OK')
