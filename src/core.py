import numpy as np, pandas as pd
from sklearn.ensemble import RandomForestRegressor

# item: (slot, base demand, unit cost, price, shortage penalty, shelf life h, safe max) - ASSUMPTIONS
ITEMS={"idli":("breakfast",90,12,25,8,4,160),"dosa":("breakfast",70,18,40,10,2,130),
"veg_meals":("lunch",120,35,60,15,4,200),"chicken_biryani":("lunch",80,70,120,25,3,140),
"samosa":("snacks",60,7,15,3,5,120)}
FEAT=["item_code","dow","exam","event_flag","holiday_eve","roll"]

def synth(days=70,seed=7):
    r=np.random.default_rng(seed); rows=[]; truth=[]
    for i,d in enumerate(pd.bdate_range("2026-08-03",periods=days)):
        event=int(r.random()<.12); day="exam" if 35<=i<45 else ("holiday_eve" if d.dayofweek==4 else "regular")
        for item,(slot,base,c,price,*_) in ITEMS.items():
            mu=base*(1+.25*event)*{"exam":.8,"holiday_eve":.85,"regular":1}[day]*(1.6 if i==52 and item=="samosa" else 1)
            true=int(r.poisson(mu*r.normal(1,.08))); prep=int(base*r.normal(1.05,.1)); sold=min(true,prep)
            key=dict(service_date=d.date().isoformat(),meal_slot=slot,item_id=item)
            rows.append({**key,"units_prepared":prep,"units_sold":sold,"leftover_units":prep-sold,"other_disposal":0,
                "price_band":"high" if price>50 else "low","event_flag":event,"day_type":day,"source":"SYNTHETIC"})
            truth.append({**key,"true_demand":true})
    return pd.DataFrame(rows),pd.DataFrame(truth)

def reconcile(df):
    d=df.copy()
    d["reconciled"]=d.units_prepared==d.units_sold+d.leftover_units+d.get("other_disposal",0)
    d["censored"]=(d.leftover_units==0)&(d.units_sold>=d.units_prepared)
    return d

def features(df,closed=()):
    d=reconcile(df); d=d[d.reconciled & ~d.service_date.isin(closed)].sort_values("service_date").reset_index(drop=True)
    # Sold-out rows are a lower bound on demand: lift to the uncensored item/day-type mean x 1.1
    ref=d[~d.censored].groupby(["item_id","day_type"]).units_sold.mean()
    est=pd.Series([ref.get((a,b),s)*1.1 for a,b,s in zip(d.item_id,d.day_type,d.units_sold)],index=d.index)
    d["target"]=np.where(d.censored,np.maximum(d.units_sold,est),d.units_sold)
    d["roll"]=d.groupby("item_id").target.transform(lambda s:s.shift().rolling(10,min_periods=1).mean())
    d["item_code"]=d.item_id.map({k:n for n,k in enumerate(ITEMS)})
    d["dow"]=pd.to_datetime(d.service_date).dt.dayofweek
    d["exam"]=(d.day_type=="exam").astype(int); d["holiday_eve"]=(d.day_type=="holiday_eve").astype(int)
    return d.dropna(subset=["roll"])

def train(d):
    """Out-of-bag residuals over all training rows give per-item uncertainty."""
    m=RandomForestRegressor(n_estimators=200,min_samples_leaf=4,random_state=1,oob_score=True).fit(d[FEAT],d.target)
    d=d.assign(res=d.target-m.oob_prediction_)
    return {"model":m,"res":{k:g.res.values for k,g in d.groupby("item_id")},"version":"v1"}

def recommend(b,d,item,dow,day_type,event,penalty=None,cost=None):
    _,_,c,price,pen,_,cap=ITEMS[item]; pen=pen if penalty is None else penalty; c=c if cost is None else cost
    x=pd.DataFrame([[list(ITEMS).index(item),dow,int(day_type=="exam"),event,int(day_type=="holiday_eve"),
        d[d.item_id==item].target.tail(10).mean()]],columns=FEAT)
    f=b["model"].predict(x)[0]; res=b["res"][item]
    under=max(price-c,0)+pen; q=under/(under+c)
    prep=int(min(cap,max(0,round(f+np.quantile(res,q)))))
    sim=np.maximum(f+res,0)
    return dict(forecast=round(float(f)),low=max(0,round(float(f+np.quantile(res,.1)))),high=round(float(f+np.quantile(res,.9))),
        prep=prep,waste_cost=round(float(c*np.maximum(prep-sim,0).mean())),lost_cost=round(float(under*np.maximum(sim-prep,0).mean())))
