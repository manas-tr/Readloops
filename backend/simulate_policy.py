"""Seeded policy mechanics comparison, explicitly NOT learner evidence."""
import json
from pathlib import Path
import random
from policy import select_exercise, ACTIONS

if __name__ == '__main__':
    results = []
    # Deliberately specified synthetic reward probabilities; no real learner data.
    environment = {'self-review': [.75, .5, .4], 'few-suggestions': [.55, .8, .45], 'many-suggestions': [.35, .55, .85]}
    for language in ('en', 'el'):
        for mode in ('fixed', 'adaptive'):
            rng = random.Random(20261201)
            history = []
            wins = 0
            actions = {action: 0 for action in ACTIONS}
            for trial in range(1500):
                bucket = trial % 3
                draft = {'dismissed': []}
                comparison = None if bucket == 0 else {'reference_words': 20, 'differences': [{'id': str(i), 'kind': 'skipped'} for i in range(1 if bucket == 1 else 6)]}
                decision = select_exercise(mode, language, draft, comparison, history, rng=rng)
                reward = rng.random() < environment[decision['context']][ACTIONS.index(decision['action'])]
                history.append((decision, {'correct': reward}))
                actions[decision['action']] += 1
                wins += reward
            results.append({'language': language, 'policy': mode, 'episodes': 1500, 'synthetic_success_rate': wins/1500, 'actions': actions})
    report = {'kind': 'Synthetic mechanics check only. Not evidence of learner benefit.', 'seed': 20261201, 'environment_probabilities': environment, 'actions_order': ACTIONS, 'note': 'The environment intentionally has context-dependent best actions. Shared English/Greek environment assumptions are synthetic, not measured language differences. These events never enter the learner database.', 'results': results}
    path = Path(__file__).resolve().parents[1] / 'reports' / 'policy-simulation.json'
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
