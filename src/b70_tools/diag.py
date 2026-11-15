import sys, glob, numpy as np
from mcap.reader import make_reader
from mcap_ros2.decoder import DecoderFactory
bag=sys.argv[1]; wt=[];wp=[];wv=[];ct=[];cv=[];jt=[];jv=[]
for f in sorted(glob.glob(bag+"/*.mcap")):
    with open(f,"rb") as fh:
        for sch,ch,msg,dec in make_reader(fh,decoder_factories=[DecoderFactory()]).iter_decoded_messages(topics=["/chassis/joint_states","/chassis_target_vel","/chassis/joint_cmd"]):
            t=msg.log_time/1e9
            if ch.topic=="/chassis/joint_states": wt.append(t); wp.append(list(dec.position)[:3]); wv.append(list(dec.velocity)[:3])
            elif ch.topic=="/chassis_target_vel": ct.append(t); cv.append(list(dec.data))
            else: jt.append(t); jv.append([list(dec.position)[:3], list(dec.velocity)[:3], list(dec.effort)[:3]])
wt=np.array(wt);wp=np.array(wp);wv=np.array(wv);ct=np.array(ct);cv=np.array(cv);jv=np.array(jv); t0=wt[0]
np.set_printoptions(precision=3,suppress=True,linewidth=220)
print("cmd len",cv.shape,"dims; wheel",wp.shape,"jointcmd",jv.shape, "rates",len(wt)/(wt[-1]-wt[0]),len(ct)/(ct[-1]-ct[0]))
print("cmd abs max",np.abs(cv).max(0)); print("wheel pos min/max",wp.min(0),wp.max(0)); print("jointcmd pos/vel/eff absmax",np.abs(jv).max(0))
for a,b in ((6.6,19.9),(32.6,41.4),(77.6,105.7)):
    m=(ct-t0>=a)&(ct-t0<=b); w=(wt-t0>=a)&(wt-t0<=b); dt=np.diff(ct[m],append=ct[m][-1])
    print(f"seg {a}-{b}: cmd integral",(cv[m]*dt[:,None]).sum(0),"cmd mean",cv[m].mean(0),"| dwheel",wp[w][-1]-wp[w][0],"| wheel vel mean",wv[w].mean(0),"| int wheel vel",(wv[w][:-1]*np.diff(wt[w])[:,None]).sum(0))
i=np.searchsorted(ct-t0,8.0); print("cmd samples @8s",cv[i:i+3]); j=np.searchsorted(wt-t0,8.0); print("wheel vel @8s",wv[j:j+3],"pos",wp[j:j+3]); k=np.searchsorted(np.array(jt)-t0,8.0); print("jointcmd @8s",jv[k])
