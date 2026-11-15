import sys, glob, numpy as np
from mcap.reader import make_reader
from mcap_ros2.decoder import DecoderFactory
wt=[];wp=[]
for f in sorted(glob.glob(sys.argv[1]+"/*.mcap")):
    with open(f,"rb") as fh:
        for sch,ch,msg,dec in make_reader(fh,decoder_factories=[DecoderFactory()]).iter_decoded_messages(topics=["/chassis/joint_states"]):
            wt.append(msg.log_time/1e9); wp.append(list(dec.position)[:3])
wt=np.array(wt); wp=np.array(wp); d=np.diff(wp,axis=0); np.set_printoptions(precision=3,suppress=True,linewidth=200)
print("pos min",wp.min(0),"max",wp.max(0))
for k in range(3):
    j=np.where(np.abs(d[:,k])>0.5)[0]; print("wheel",k+1,"jumps",len(j),"sizes",np.round(d[j,k][:12],3),"at t",np.round(wt[j][:12]-wt[0],1), "values before",np.round(wp[j,k][:6],3))
