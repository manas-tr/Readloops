"""Fixed baseline and transparent contextual epsilon-greedy selection.

Reward is first-attempt exercise correctness, NOT a claim of reading improvement.
Evaluation sessions never train the policy. Statistics are derived from saved
answers so retries and deleted sessions cannot leave duplicate/stale updates.
"""
import random

ACTIONS = ('comprehension', 'cloze', 'order')
EPSILON = 0.2
POLICY_VERSION = 'context-egreedy-v1'


def context_for(draft, comparison):
    if comparison is None:
        return 'self-review'
    kept = [item for item in comparison['differences'] if item['id'] not in draft.get('dismissed', [])]
    return 'few-suggestions' if len(kept) / comparison['reference_words'] <= .15 else 'many-suggestions'


def fixed_action(draft, comparison):
    """Fixed-v1: omissions -> cloze; additions -> sequence; otherwise comprehension."""
    kept = [] if comparison is None else [item for item in comparison['differences'] if item['id'] not in draft.get('dismissed', [])]
    if any(item['kind'] == 'skipped' for item in kept):
        return 'cloze'
    if any(item['kind'] == 'added' for item in kept):
        return 'order'
    return 'comprehension'


def distribution(history, context):
    counts = {action: [0, 0] for action in ACTIONS}
    for decision, answer in history:
        if decision['policy'] == 'adaptive' and decision['context'] == context:
            counts[decision['action']][0] += int(answer['correct'])
            counts[decision['action']][1] += 1
    means = {action: (wins + 1) / (trials + 2) for action, (wins, trials) in counts.items()}
    best = [action for action in ACTIONS if means[action] == max(means.values())]
    probabilities = {action: EPSILON / len(ACTIONS) + ((1 - EPSILON) / len(best) if action in best else 0) for action in ACTIONS}
    return probabilities, counts


def select_exercise(mode, language, draft, comparison, history, evaluation=False, rng=None):
    rng = rng or random.SystemRandom()
    context = context_for(draft, comparison)
    policy = 'fixed' if evaluation else rng.choice(('fixed', 'adaptive')) if mode == 'comparison' else mode
    if evaluation:
        action, probabilities, counts = 'comprehension', {'comprehension': 1.0}, {}
    elif policy == 'fixed':
        action = fixed_action(draft, comparison)
        probabilities, counts = {candidate: float(candidate == action) for candidate in ACTIONS}, {}
    else:
        probabilities, counts = distribution(history, context)
        action = rng.choices(list(probabilities), weights=list(probabilities.values()))[0]
    return {'policy': policy, 'version': POLICY_VERSION if policy == 'adaptive' else 'fixed-v1', 'language': language, 'context': context, 'action': action, 'probabilities': probabilities, 'action_probability': probabilities[action], 'arm_probability': .5 if mode == 'comparison' and not evaluation else 1.0, 'selection_mode': mode, 'epsilon': EPSILON if policy == 'adaptive' else 0, 'counts_before': counts, 'evaluation': evaluation, 'reward_definition': 'first-attempt exercise correctness; a surrogate, not learning gain'}
