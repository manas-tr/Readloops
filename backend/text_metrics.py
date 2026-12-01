"""Text-only metrics. These cannot diagnose pronunciation or reading ability."""
from scoring import align, tokenize


def distance(left, right):
    previous = list(range(len(right) + 1))
    for i, first in enumerate(left, 1):
        current = [i]
        for j, second in enumerate(right, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j-1] + (first != second)))
        previous = current
    return previous[-1]


def errors(reference, transcript, language):
    expected = tokenize(reference, language)
    actual = tokenize(transcript, language)
    if not expected:
        raise ValueError('A human reference must contain words.')
    counts = align(reference, transcript, language)['counts'] if actual else {'skipped': len(expected), 'changed': 0, 'added': 0}
    first, second = (' '.join(word[1] for word in words) for words in (expected, actual))
    return {'word_errors': sum(counts.values()), 'reference_words': len(expected), 'character_errors': distance(first, second), 'reference_characters': len(first), 'counts': counts}
