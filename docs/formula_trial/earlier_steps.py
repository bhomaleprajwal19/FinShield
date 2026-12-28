import sys, numpy as np, xgboost as xgb
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'ml'))
import trust
from teachers import load
from trees import train_tree_student, train_tree_teacher
from sklearn.ensemble import RandomForestClassifier
seed=int(sys.argv[1]); g=load(seed); X,y,step,own=g['x'],g['y'],g['step'],g['owner']
cache={}
def teacher(k,h):
    if (k,h) not in cache:
        m=(own==k)&(y>=0)&(step<=h)
        rf=RandomForestClassifier(n_estimators=100,max_features='sqrt',n_jobs=1,random_state=seed).fit(X[m],y[m],sample_weight=0.5**((h-step[m])/16))
        b=train_tree_teacher(X[m],y[m],step[m],h,seed)
        cache[k,h]=lambda q,rf=rf,b=b: 0.75*rf.predict_proba(q)[:,1]+0.25*b.predict_proba(q)[:,1]
    return cache[k,h]
rows=[]
rngs=[np.random.default_rng(seed),np.random.default_rng(seed)]
frauds=np.array([[((own==k)&(y==1)&(step==s)).sum() for s in range(35)] for k in range(3)])
for t in range(23,35):
    known=[t-d for d in (1,4,8)]
    sh=np.where((own==3)&(step<=t))[0]; p=np.stack([teacher(k,h)(X[sh]) for k,h in enumerate(known)])
    conf=frauds.copy()
    for k,d in enumerate((1,4,8)): conf[k,t-d+1:]=0
    studs=[]
    for i,tr in enumerate((trust.bank_trust(conf,t),np.full(3,1/3))):
        merge=lambda q,i=i,tr=tr: trust.blend(q,trust.transaction_weights(q,tr) if i==0 else np.repeat(tr[:,None],q.shape[1],1))
        a=merge(p); imp=trust.lesson_importance(p,a,step[sh],t) if i==0 else np.ones(len(sh))
        extra=trust.practice_questions(X[sh],imp,40000,rngs[i])
        p2=np.stack([teacher(k,h)(extra) for k,h in enumerate(known)])
        studs.append(train_tree_student(np.vstack([X[sh],extra]),np.r_[a,merge(p2)],np.r_[imp,np.ones(40000)],seed))
    share=trust.bank_trust(conf,t)
    for k in range(3):
        now=np.where((own==k)&(y>=0)&(step==t))[0]
        rows.append(np.stack([np.full(len(now),k),np.full(len(now),t),y[now],teacher(k,known[k])(X[now]),studs[0].predict(X[now]),studs[1].predict(X[now]),np.full(len(now),share[k])],1))
np.save(f'/tmp/tune/dev_{seed}.npy',np.vstack(rows)); print('seed',seed,'done',flush=True)
