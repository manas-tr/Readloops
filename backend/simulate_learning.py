"""Deterministic synthetic bandit sanity check. NEVER a learner-effect result."""
import json
from pathlib import Path
import numpy as np
from learning import ACTIONS,action_distribution


def simulate(seed,policy,steps=400):
    rng=np.random.default_rng(seed)
    records,pending=[],None
    regret,rewards=0.,0.
    curve=[]
    for t in range(steps):
        if pending:
            records.append(pending)
        context=int(rng.integers(3))
        x=[1.,.5 if context else .1,.4 if context==1 else 0.,.4 if context==2 else 0.,min(t/50,1.),.5,.3,1.]
        kind=('comprehension','cloze','order')[context]
        fixed=kind+':supported'
        distribution,_=action_distribution(policy,x,records,fixed)
        # Known toy world: next-reading reward depends on exercise/context match.
        means={a:.2+.5*float(a.split(':')[0]==kind)+.1*float(a.endswith(':independent') and context==0) for a in ACTIONS}
        action=str(rng.choice(ACTIONS,p=[distribution[a] for a in ACTIONS]))
        reward=float(rng.random()<means[action])
        regret+=max(means.values())-means[action]
        rewards+=reward
        pending=({'action_key':action,'features':x},reward)
        if (t+1)%50==0:
            curve.append({'step':t+1,'cumulative_expected_regret':regret,'mean_observed_reward':rewards/(t+1)})
    return curve


def main():
    report={'synthetic':True,'seeds':list(range(5)),'steps':400,
            'notice':'Known artificial reward function, one-step delayed reward. Checks algorithms only. Not evidence of reading improvement, language performance or superiority on learners.', 'languages':{}}
    for language in ('en','el'):
        report['languages'][language]={}
        for policy in ('fixed','epsilon','linucb'):
            runs=[simulate(seed+(100 if language=='el' else 0),policy) for seed in range(5)]
            report['languages'][language][policy]=[{'step':runs[0][i]['step'],
                'mean_cumulative_expected_regret':float(np.mean([r[i]['cumulative_expected_regret'] for r in runs])),
                'mean_observed_reward':float(np.mean([r[i]['mean_observed_reward'] for r in runs]))} for i in range(len(runs[0]))]
    path=Path(__file__).resolve().parents[1]/'reports/advanced-policy-simulation.json'
    path.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(path)


if __name__=='__main__': main()
