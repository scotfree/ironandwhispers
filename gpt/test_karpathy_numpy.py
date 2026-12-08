"""The numpy port against the original: same weights in, same numbers out.

Skipped if `karpathy.py` cannot be found (see `gpt/shim.py`).
"""

import random

import numpy as np
import pytest

from gpt import karpathy_numpy as KN

try:
    from gpt.shim import K
except FileNotFoundError:  # pragma: no cover
    K = None

pytestmark = pytest.mark.skipif(K is None, reason="karpathy.py not found")

DOCS = ["anna", "bob", "carla", "dave", "evelyn", "frank"]


def pair(seed=3, **overrides):
    """The same model in both implementations, from the same seed."""
    small = dict(n_embd=8, n_head=2, n_layer=2, block_size=10)
    small.update(overrides)
    k = K.new_model_config(DOCS, verbose=False, seed=seed, **small)
    n = KN.new_model_config(DOCS, verbose=False, seed=seed, **small)
    return k, n


def k_weights(config):
    return [p.data for mat in config['state_dict'].values() for row in mat for p in row]


def test_same_seed_gives_the_same_weights():
    k, n = pair()
    assert np.array_equal(KN.get_weights(n), np.array(k_weights(k)))


def test_weights_load_from_a_flat_list_in_the_sources_order():
    k, _ = pair(seed=1)
    _, n = pair(seed=2)
    KN.set_weights(n, k_weights(k))
    assert np.array_equal(KN.get_weights(n), np.array(k_weights(k)))


def test_incremental_logits_match_the_source():
    k, n = pair()
    tokens = [k['BOS'], 0, 3, 1, 4, 1, 5]
    kk, kv = [[] for _ in range(2)], [[] for _ in range(2)]
    nk, nv = [[] for _ in range(2)], [[] for _ in range(2)]
    for pos, t in enumerate(tokens):
        ref = [v.data for v in K.gpt(k, t, pos, kk, kv)]
        got = KN.gpt(n, t, pos, nk, nv)
        np.testing.assert_allclose(got, ref, rtol=1e-10, atol=1e-12)


def test_sequence_logits_match_incremental():
    _, n = pair()
    tokens = [n['BOS'], 2, 7, 1, 8, 2, 8]
    ks, vs = [[] for _ in range(2)], [[] for _ in range(2)]
    rows = [KN.gpt(n, t, pos, ks, vs) for pos, t in enumerate(tokens)]
    np.testing.assert_allclose(KN.gpt_sequence(n, tokens).data, np.stack(rows), rtol=1e-10, atol=1e-12)


def test_a_padded_batch_matches_each_sequence_alone():
    _, n = pair()
    a = [n['BOS'], 1, 2, 3, 4, 5]
    b = [n['BOS'], 6, 7]
    batch = KN.gpt_sequence(n, [a, b + [0, 0, 0]]).data
    np.testing.assert_allclose(batch[0], KN.gpt_sequence(n, a).data, rtol=1e-10, atol=1e-12)
    np.testing.assert_allclose(batch[1, :3], KN.gpt_sequence(n, b).data, rtol=1e-10, atol=1e-12)


def test_gradients_match_the_source():
    """The loss of the source's train() on one document, and its gradient on every weight."""
    k, n = pair()
    uchars, BOS = k['uchars'], k['BOS']
    tokens = [BOS] + [uchars.index(c) for c in "carla"] + [BOS]
    m = len(tokens) - 1

    kk, kv = [[] for _ in range(2)], [[] for _ in range(2)]
    losses = []
    for pos in range(m):
        probs = K.softmax(K.gpt(k, tokens[pos], pos, kk, kv))
        losses.append(-probs[tokens[pos + 1]].log())
    loss = (1 / m) * sum(losses)
    loss.backward()
    ref_grads = np.array([p.grad for mat in k['state_dict'].values() for row in mat for p in row])

    logp = KN.log_softmax(KN.gpt_sequence(n, tokens[:m]))
    nloss = -(logp[np.arange(m), tokens[1:]].sum()) / m
    nloss.backward()

    assert float(nloss.data) == pytest.approx(loss.data, rel=1e-10)
    np.testing.assert_allclose(KN.get_grads(n), ref_grads, rtol=1e-8, atol=1e-12)


def test_masked_log_softmax_matches_a_softmax_over_the_legal_subset():
    """How a policy restricts itself to legal moves: mask, don't slice."""
    logits = KN.Tensor(np.array([0.3, -1.2, 2.0, 0.5]))
    legal = [0, 2]
    mask = np.full(4, KN.NEG)
    mask[legal] = 0
    logp = KN.log_softmax(logits + mask)
    sub = KN.softmax(np.array([0.3, 2.0]))
    np.testing.assert_allclose(np.exp(logp.data[legal]), sub, rtol=1e-12)
    logp[2].backward()
    assert np.all(np.isfinite(logits.grad))
    assert logits.grad[1] == 0 and logits.grad[3] == 0


def test_train_follows_the_source_step_for_step():
    k, n = pair(n_layer=1)
    K.train(k, DOCS, num_steps=5, verbose=False)
    KN.train(n, DOCS, num_steps=5, verbose=False)
    np.testing.assert_allclose(KN.get_weights(n), k_weights(k), rtol=1e-7, atol=1e-10)


def test_adam_resumes_where_it_left_off():
    rng = np.random.default_rng(0)
    w = rng.normal(size=6)
    grads = [rng.normal(size=6) for _ in range(4)]

    straight = KN.Adam(6)
    w1 = w
    for g in grads:
        w1 = straight.step(w1, g)

    first = KN.Adam(6)
    w2 = w
    for g in grads[:2]:
        w2 = first.step(w2, g)
    second = KN.Adam(6)
    second.load_state(first.state())
    for g in grads[2:]:
        w2 = second.step(w2, g)
    np.testing.assert_allclose(w2, w1, rtol=1e-12)


def test_generate_draws_the_same_samples_as_the_source():
    k, n = pair()
    assert KN.generate(n, num_samples=5, verbose=False, seed=7) == \
        K.generate(k, num_samples=5, verbose=False, seed=7)
