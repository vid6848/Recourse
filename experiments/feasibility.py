"""Throwaway check: do realistic faults change real loan decisions, and does replay see it?

No packages needed. Data: HMDA, Vermont 2023, originated and denied applications.
Run: python3 experiments/feasibility.py path/to/vermont.csv
"""
import csv,sys,math,random,bisect
from concurrent.futures import ProcessPoolExecutor
R=list(csv.DictReader(open(sys.argv[1])))
NA=None
def n(v):
    try:return float(v)
    except:return NA
def dti(v):
    if v=='<20%':return 15.
    if v=='>60%':return 65.
    if '-' in v:
        a=v.replace('%','').replace('<','').split('-');return (float(a[0])+float(a[1]))/2
    return n(v)
C=['income','loan','value','ltv','dti','term','purpose','ltype','lien','occ']
def row(r):
    return [n(r['income']),n(r['loan_amount']),n(r['property_value']),n(r['loan_to_value_ratio']),dti(r['debt_to_income_ratio']),n(r['loan_term']),n(r['loan_purpose']),n(r['loan_type']),n(r['lien_status']),n(r['occupancy_type'])]
def full(b): # adds loan to income
    i,l=b[0],b[1];return b+[l/(i*1000) if i and l else NA]
B=[row(r) for r in R];Y=[int(r['action_taken']=='1') for r in R]
ix=list(range(len(B)));random.Random(0).shuffle(ix);h=len(ix)//2;TR,TE=ix[:h],ix[h:]
F=11;X=[full(b) for b in B]
def fit(args):
    seed,Yv=args;g=random.Random(seed);s=[g.choice(TR) for _ in TR];y=[Yv[i] for i in s]
    cuts=[];cod=[]
    for f in range(F):
        v=sorted(X[i][f] for i in s if X[i][f] is not NA);c=sorted({v[k*len(v)//24] for k in range(1,24)});cuts.append(c)
        cod.append([0 if X[i][f] is NA else 1+bisect.bisect_right(c,X[i][f]) for i in s])
    m=sum(y)/len(y);f0=math.log(m/(1-m));sc=[f0]*len(s);tabs=[[0.]*(len(c)+2) for c in cuts]
    for it in range(110): # cyclic additive boosting, one feature per round
        f=it%F;G=[0.]*len(tabs[f]);H=[1e-9+3.]*len(tabs[f]);k=cod[f]
        for j,a in enumerate(sc):
            p=1/(1+math.exp(-a));q=k[j];G[q]+=y[j]-p;H[q]+=p*(1-p)
        d=[.6*a/b for a,b in zip(G,H)]
        for q,a in enumerate(d):tabs[f][q]+=a
        for j,q in enumerate(k):sc[j]+=d[q]
    return f0,cuts,tabs
def score(M,x):
    f0,c,t=M;return f0+sum(t[f][0 if x[f] is NA else 1+bisect.bisect_right(c[f],x[f])] for f in range(F))
def main():
    g=random.Random(3);Yb=[0 if y and B[i][6]==1 and g.random()<.45 else y for i,y in enumerate(Y)]
    jobs=[(1,Y)]+[(100+k,Y) for k in range(5)]+[(300,Y),(301,Yb)]
    with ProcessPoolExecutor(4) as e:M=list(e.map(fit,jobs))
    m=M[0];S=[score(m,X[i]) for i in TE];N=len(TE);t=0.
    pos=sorted(S[k] for k,i in enumerate(TE) if Y[i]);neg=[S[k] for k,i in enumerate(TE) if not Y[i]]
    auc=sum(len(pos)-bisect.bisect_right(pos,a) for a in neg)/(len(pos)*len(neg))
    base=[a>=t for a in S]
    print('rows',len(B),'decisions replayed',N,'AUC %.3f'%auc,'approve %.3f actual %.3f'%(sum(base)/N,sum(Y[i] for i in TE)/N))
    print('exact reproduce',all(score(m,X[i])==S[k] for k,i in enumerate(TE)))
    q=random.Random(9);seg=[q.random()<.3 for _ in TE]
    def rep(name,fn,th=0.):
        T=C_=Hm=W=bad=0
        for k,i in enumerate(TE):
            b=list(B[i]);
            if seg[k]:fn(b)
            x=full(b);tch=x!=X[i] or th!=0;dec=score(m,x)>=th;ch=dec!=base[k]
            T+=tch;C_+=ch;Hm+=ch and base[k];W+=ch and not base[k];bad+=ch and not tch
        print(f'{name:24} exposed {sum(seg) if not th else N:5} touched {T:5} changed {C_:4} harmed {Hm:4} wrongly approved {W:4} missed by skipping {bad}')
    def a(b):
        if b[0]:b[0]/=12
    def z(b):
        if b[4] is NA:b[4]=0.
    def l(b):
        if b[3]:b[3]/=100
    rep('monthly income',a);rep('missing debt ratio = 0',z);rep('loan ratio as fraction',l);rep('cutoff .50 to .65',lambda b:0,math.log(.65/.35));rep('harmless change',lambda b:0)
    P=[[score(M[j],X[i])>=t for i in TE] for j in range(1,8)];cl=P[:5]
    for nm,o in(('corrupted labels',P[6]),('nothing wrong (control)',P[5])):
        d=[sum(c[k]!=o[k] for c in cl) for k in range(N)]
        print(f'{nm:24} one retrain says changed {sum(cl[0][k]!=o[k] for k in range(N)):4} | five agree {sum(v==5 for v in d):4} | unstable {sum(0<v<5 for v in d):4}')
if __name__=='__main__':main()
