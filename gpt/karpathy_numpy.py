"""Karpathy's dependency-free GPT, ported to numpy and kept as close to the source as it goes.

`karpathy.py` (in the sibling lcgpt project) does everything on scalar `Value`s. This
file does the same things on arrays. The names, the order of the parameters, the
architecture and the arithmetic are the source's, so weights move between the two
unchanged and the two give the same logits to floating-point precision —
`gpt/test_karpathy_numpy.py` checks that against the original.

What differs, and why:

- `Value` becomes `Tensor`: the same autograd (children, a topological sort, the
  chain rule backwards), except a child's local gradient is a function of the
  upstream gradient rather than a number, because for a matrix product it cannot be
  a number.
- `gpt()` keeps its signature — one token at a time with a KV cache — but runs on
  plain arrays and builds no graph. It is for generation and play.
- `gpt_sequence()` is new: the whole sequence, or a batch of them, in one pass, with
  a causal mask standing in for the KV cache. It builds the graph and is what
  training calls. Positions are independent of what comes after them, so
  right-padding a batch to one length needs no extra mask.
- `Adam` is lifted out of `train()` and can save and restore its moments, so a run
  can be continued rather than restarted.

Nothing here knows about any particular use. Keep it that way.
"""

import math
import random

import numpy as np

# Configuration and Computation
CONFIG_DEFAULTS = {
    'n_layer': 1,     # depth of the transformer neural network (number of layers)
    'n_embd': 16,     # width of the network (embedding dimension)
    'block_size': 16, # maximum context length of the attention window
    'n_head': 4,      # number of attention heads
    'token_type': 'letter',
    'learning_rate': 0.01,
    'beta1': 0.85,
    'beta2': 0.99,
    'eps_adam': 1e-8
}

# Stands in for minus infinity in masks: exp() of it is exactly 0 in float64, and
# unlike -inf it never meets a 0 to make a nan in the backward pass.
NEG = -1e9


# Let there be Autograd, on arrays

def _unbroadcast(grad, shape):
    """Sum `grad` back down to `shape`, undoing numpy broadcasting."""
    while grad.ndim > len(shape):
        grad = grad.sum(axis=0)
    for axis, size in enumerate(shape):
        if size == 1 and grad.shape[axis] != 1:
            grad = grad.sum(axis=axis, keepdims=True)
    return grad


class Tensor:
    __slots__ = ('data', 'grad', '_children', '_local_grads')

    def __init__(self, data, children=(), local_grads=()):
        self.data = np.asarray(data, dtype=np.float64) # array calculated during forward pass
        self.grad = None                    # derivative of the loss w.r.t. this node, from the backward pass
        self._children = children           # children of this node in the computation graph
        self._local_grads = local_grads     # one function per child: upstream grad -> that child's grad

    @property
    def shape(self): return self.data.shape

    def __add__(self, other):
        other = other if isinstance(other, Tensor) else Tensor(other)
        a, b = self.shape, other.shape
        return Tensor(self.data + other.data, (self, other),
                      (lambda g: _unbroadcast(g, a), lambda g: _unbroadcast(g, b)))

    def __mul__(self, other):
        other = other if isinstance(other, Tensor) else Tensor(other)
        a, b = self.shape, other.shape
        sd, od = self.data, other.data
        return Tensor(sd * od, (self, other),
                      (lambda g: _unbroadcast(g * od, a), lambda g: _unbroadcast(g * sd, b)))

    def __matmul__(self, other):
        a, b = self.data, other.data
        def grad_a(g):
            out = g @ np.swapaxes(b, -1, -2)
            return _unbroadcast(out, a.shape)
        def grad_b(g):
            if b.ndim == 2 and a.ndim > 2:
                # a weight matrix under a batch: fold the batch into rows, one 2-D product
                return a.reshape(-1, a.shape[-1]).T @ g.reshape(-1, g.shape[-1])
            out = np.swapaxes(a, -1, -2) @ g
            return _unbroadcast(out, b.shape)
        return Tensor(a @ b, (self, other), (grad_a, grad_b))

    def __pow__(self, other):
        d = self.data
        return Tensor(d**other, (self,), (lambda g: g * other * d**(other - 1),))

    def log(self):
        d = self.data
        return Tensor(np.log(d), (self,), (lambda g: g / d,))

    def exp(self):
        e = np.exp(self.data)
        return Tensor(e, (self,), (lambda g: g * e,))

    def relu(self):
        d = self.data
        return Tensor(np.maximum(d, 0), (self,), (lambda g: g * (d > 0),))

    def sum(self, axis=None, keepdims=False):
        shape = self.shape
        def grad(g):
            if axis is not None and not keepdims:
                g = np.expand_dims(g, axis)
            return np.broadcast_to(g, shape)
        return Tensor(self.data.sum(axis=axis, keepdims=keepdims), (self,), (grad,))

    def __getitem__(self, index):
        shape = self.shape
        def grad(g):
            out = np.zeros(shape)
            np.add.at(out, index, g)
            return out
        return Tensor(self.data[index], (self,), (grad,))

    def reshape(self, *shape):
        old = self.shape
        return Tensor(self.data.reshape(*shape), (self,), (lambda g: g.reshape(old),))

    def transpose(self, *axes):
        inverse = np.argsort(axes)
        return Tensor(self.data.transpose(*axes), (self,), (lambda g: g.transpose(*inverse),))

    def __neg__(self): return self * -1
    def __radd__(self, other): return self + other
    def __sub__(self, other): return self + (-other)
    def __rsub__(self, other): return other + (-self)
    def __rmul__(self, other): return self * other
    def __truediv__(self, other): return self * other**-1 if isinstance(other, Tensor) else self * (1 / other)
    def __rtruediv__(self, other): return other * self**-1

    def backward(self):
        topo = []
        visited = set()
        def build_topo(v):
            # iterative, because a sequence's graph is deeper than Python's recursion limit allows
            stack = [(v, False)]
            while stack:
                node, done = stack.pop()
                if done:
                    topo.append(node)
                elif node not in visited:
                    visited.add(node)
                    stack.append((node, True))
                    stack.extend((child, False) for child in node._children)
        build_topo(self)
        for v in topo:
            v.grad = None
        self.grad = np.ones_like(self.data)
        for v in reversed(topo):
            if v.grad is None:
                continue
            for child, local_grad in zip(v._children, v._local_grads):
                contribution = local_grad(v.grad)
                child.grad = contribution if child.grad is None else child.grad + contribution


# GPT Model and Attention

def rmsnorm(x):
    """Normalise over the last axis. Works on arrays and on Tensors."""
    if isinstance(x, Tensor):
        ms = (x * x).sum(axis=-1, keepdims=True) / x.shape[-1]
        scale = (ms + 1e-5) ** -0.5
        return x * scale
    ms = (x * x).sum(axis=-1, keepdims=True) / x.shape[-1]
    return x * (ms + 1e-5) ** -0.5

def softmax(logits, axis=-1):
    """Over the last axis. Works on arrays and on Tensors."""
    max_val = logits.data.max(axis=axis, keepdims=True) if isinstance(logits, Tensor) \
        else logits.max(axis=axis, keepdims=True)
    exps = (logits - max_val).exp() if isinstance(logits, Tensor) else np.exp(logits - max_val)
    total = exps.sum(axis=axis, keepdims=True)
    return exps / total

def log_softmax(logits, axis=-1):
    """log(softmax(logits)) without taking the log of an underflowed probability."""
    max_val = logits.data.max(axis=axis, keepdims=True)
    shifted = logits - max_val
    return shifted - shifted.exp().sum(axis=axis, keepdims=True).log()

def linear(x, w):
    """x @ w.T: `w` is (nout, nin) as in the source, `x` is (..., nin)."""
    if isinstance(x, Tensor):
        return x @ w.transpose(1, 0)
    return x @ w.T

def init_params(config, seed=None):
    """Initialise a fresh set of weights in `config`, in place.

    Draws the same random numbers in the same order as the source, so the same seed
    gives the same weights in both.
    """
    random.seed(seed)
    config['head_dim'] = config['n_embd'] // config['n_head']    # derived dimension of each head

    n_embd, vocab_size, block_size = config['n_embd'], config['vocab_size'], config['block_size']

    matrix = lambda nout, nin, std=0.08: Tensor([[random.gauss(0, std) for _ in range(nin)] for _ in range(nout)])

    state_dict = {'wte': matrix(vocab_size, n_embd), 'wpe': matrix(block_size, n_embd), 'lm_head': matrix(vocab_size, n_embd)}
    for i in range(config['n_layer']):
        state_dict[f'layer{i}.attn_wq'] = matrix(n_embd, n_embd)
        state_dict[f'layer{i}.attn_wk'] = matrix(n_embd, n_embd)
        state_dict[f'layer{i}.attn_wv'] = matrix(n_embd, n_embd)
        state_dict[f'layer{i}.attn_wo'] = matrix(n_embd, n_embd)
        state_dict[f'layer{i}.mlp_fc1'] = matrix(4 * n_embd, n_embd)
        state_dict[f'layer{i}.mlp_fc2'] = matrix(n_embd, 4 * n_embd)
    config['state_dict'] = state_dict
    return config

def params(config):
    """The weight matrices, in the source's order."""
    return list(config['state_dict'].values())

def get_weights(config):
    """Every weight as one flat array, in the order the source's `params` list has them."""
    return np.concatenate([p.data.ravel() for p in params(config)])

def set_weights(config, weights):
    """Load a flat array (or list) of weights, such as one saved from the source."""
    weights = np.asarray(weights, dtype=np.float64)
    offset = 0
    for p in params(config):
        n = p.data.size
        p.data = weights[offset:offset + n].reshape(p.data.shape).copy()
        offset += n
    if offset != len(weights):
        raise ValueError(f"expected {offset} weights, got {len(weights)}")

def get_grads(config):
    """Every gradient as one flat array, in the same order as `get_weights`; zero where none."""
    return np.concatenate([(p.grad if p.grad is not None else np.zeros_like(p.data)).ravel()
                           for p in params(config)])

def zero_grads(config):
    for p in params(config):
        p.grad = None


def gpt(config, token_id, pos_id, keys, values):
    """One token at a time, with a KV cache: the source's signature, on plain arrays.

    No graph is built, so this is for generation and play, not for training.
    Returns the logits as an array.
    """
    state_dict = config['state_dict']
    n_layer, n_head, head_dim = config['n_layer'], config['n_head'], config['head_dim']

    tok_emb = state_dict['wte'].data[token_id] # token embedding
    pos_emb = state_dict['wpe'].data[pos_id] # position embedding
    x = tok_emb + pos_emb # joint token and position embedding
    x = rmsnorm(x) # note: not redundant due to backward pass via the residual connection

    for li in range(n_layer):
        # 1) Multi-head Attention block
        x_residual = x
        x = rmsnorm(x)
        q = linear(x, state_dict[f'layer{li}.attn_wq'].data)
        k = linear(x, state_dict[f'layer{li}.attn_wk'].data)
        v = linear(x, state_dict[f'layer{li}.attn_wv'].data)
        keys[li].append(k)
        values[li].append(v)
        K_all, V_all = np.stack(keys[li]), np.stack(values[li])   # (t, n_embd)
        x_attn = []
        for h in range(n_head):
            hs = h * head_dim
            q_h = q[hs:hs+head_dim]
            k_h = K_all[:, hs:hs+head_dim]
            v_h = V_all[:, hs:hs+head_dim]
            attn_logits = k_h @ q_h / head_dim**0.5
            attn_weights = softmax(attn_logits)
            head_out = attn_weights @ v_h
            x_attn.append(head_out)
        x = linear(np.concatenate(x_attn), state_dict[f'layer{li}.attn_wo'].data)
        x = x + x_residual
        # 2) MLP block
        x_residual = x
        x = rmsnorm(x)
        x = linear(x, state_dict[f'layer{li}.mlp_fc1'].data)
        x = np.maximum(x, 0)
        x = linear(x, state_dict[f'layer{li}.mlp_fc2'].data)
        x = x + x_residual

    logits = linear(x, state_dict['lm_head'].data)
    return logits


def gpt_sequence(config, token_ids):
    """The whole sequence in one pass, building the graph: what training calls.

    `token_ids` is (T,) or a batch (B, T); positions are 0..T-1. Returns logits as a
    Tensor, (T, vocab) or (B, T, vocab): row t is what `gpt()` returns after being fed
    tokens 0..t. Sequences of different lengths can be right-padded with any token —
    a position never attends to what comes after it.
    """
    state_dict = config['state_dict']
    n_layer, n_head, head_dim, n_embd = config['n_layer'], config['n_head'], config['head_dim'], config['n_embd']

    token_ids = np.asarray(token_ids)
    single = token_ids.ndim == 1
    if single:
        token_ids = token_ids[None, :]
    B, T = token_ids.shape

    tok_emb = state_dict['wte'][token_ids]          # (B, T, C)
    pos_emb = state_dict['wpe'][np.arange(T)]       # (T, C)
    x = tok_emb + pos_emb
    x = rmsnorm(x)

    causal = np.triu(np.full((T, T), NEG), k=1)     # position t sees 0..t, as the KV cache does

    def heads(t):  # (B, T, C) -> (B, H, T, hd)
        return t.reshape(B, T, n_head, head_dim).transpose(0, 2, 1, 3)

    for li in range(n_layer):
        # 1) Multi-head Attention block
        x_residual = x
        x = rmsnorm(x)
        q = heads(linear(x, state_dict[f'layer{li}.attn_wq']))
        k = heads(linear(x, state_dict[f'layer{li}.attn_wk']))
        v = heads(linear(x, state_dict[f'layer{li}.attn_wv']))
        attn_logits = (q @ k.transpose(0, 1, 3, 2)) / head_dim**0.5 + causal
        attn_weights = softmax(attn_logits)
        x_attn = (attn_weights @ v).transpose(0, 2, 1, 3).reshape(B, T, n_embd)  # heads side by side, in order
        x = linear(x_attn, state_dict[f'layer{li}.attn_wo'])
        x = x + x_residual
        # 2) MLP block
        x_residual = x
        x = rmsnorm(x)
        x = linear(x, state_dict[f'layer{li}.mlp_fc1'])
        x = x.relu()
        x = linear(x, state_dict[f'layer{li}.mlp_fc2'])
        x = x + x_residual

    logits = linear(x, state_dict['lm_head'])
    return logits[0] if single else logits


# Let there be Adam, the blessed optimizer and its buffers

class Adam:
    """The update from the source's `train()`, over one flat weight vector.

    Same moments, same bias correction. `lr_scale` carries any decay schedule. The
    moments and the step count go into `state()` and back through `load_state()`, so a
    run continued from a checkpoint carries on rather than starting the optimizer cold.
    """

    def __init__(self, size, learning_rate=0.01, beta1=0.85, beta2=0.99, eps_adam=1e-8):
        self.learning_rate, self.beta1, self.beta2, self.eps_adam = learning_rate, beta1, beta2, eps_adam
        self.m = np.zeros(size) # first moment buffer
        self.v = np.zeros(size) # second moment buffer
        self.t = 0

    def step(self, weights, grads, lr_scale=1.0):
        """Return the updated weights."""
        self.t += 1
        beta1, beta2 = self.beta1, self.beta2
        grads = np.asarray(grads, dtype=np.float64)
        self.m = beta1 * self.m + (1 - beta1) * grads
        self.v = beta2 * self.v + (1 - beta2) * grads ** 2
        m_hat = self.m / (1 - beta1 ** self.t)
        v_hat = self.v / (1 - beta2 ** self.t)
        return np.asarray(weights) - self.learning_rate * lr_scale * m_hat / (v_hat ** 0.5 + self.eps_adam)

    def state(self):
        return {'m': self.m.tolist(), 'v': self.v.tolist(), 't': self.t}

    def load_state(self, state):
        self.m, self.v, self.t = np.asarray(state['m']), np.asarray(state['v']), state['t']


# Machine Learning - Input
def doc_to_tokens(doc, token_type):
    if token_type == 'letter':
        return list(doc)
    WORD_TRIM = '!"\'(),-.?—'
    cleaned = (w.strip(WORD_TRIM) for w in doc.lower().replace('’', "'").split())
    return [w for w in cleaned if w]

def new_tokenizer(docs, token_type='letter', **overrides):
    """Build a config and its tokenizer from `docs`."""
    config = CONFIG_DEFAULTS.copy()
    config.update(overrides)
    config['token_type'] = token_type
    config['uchars'] = sorted({t for d in docs for t in doc_to_tokens(d, token_type)}) # unique tokens become ids 0..n-1
    config['vocab_size'] = len(config['uchars']) + 1             # +1 is for BOS
    config['BOS'] = len(config['uchars'])                        # id of the Beginning of Sequence token
    return config

def new_model_config(docs, token_type='letter', verbose=True, seed=None, **overrides):
    """Build a tokenizer from `docs` and initialise a fresh set of weights."""
    config = new_tokenizer(docs, token_type, **overrides)
    init_params(config, seed)
    if verbose:
        block_size = config['block_size']
        print(f"vocab size: {config['vocab_size']} ({token_type} tokens)")
        print(f"Dimensions: {config['n_layer']} x  {config['n_embd']} x {config['n_embd']} ")
        print(f"Num. Params: {get_weights(config).size}")
        over = sum(1 for d in docs if len(doc_to_tokens(d, token_type)) + 1 > block_size)
        if over:
            print(f"note: {over} of {len(docs)} documents ({100 * over / len(docs):.0f}%) are longer than "
                  f"block_size={block_size} and will be truncated")
    return config


def train(config, docs, num_steps=1000, verbose=True, **hyper):
    """Train `config` in place on `docs`, one document per step. Returns the config."""
    config.update(hyper)
    uchars, BOS = config['uchars'], config['BOS']
    block_size, token_type = config['block_size'], config['token_type']

    adam = Adam(get_weights(config).size, config['learning_rate'],
                config['beta1'], config['beta2'], config['eps_adam'])

    for step in range(num_steps):

        # Take single document, tokenize it, surround it with BOS special token on both sides
        doc = docs[step % len(docs)]
        tokens = [BOS] + [uchars.index(tok) for tok in doc_to_tokens(doc, token_type)] + [BOS]
        n = min(block_size, len(tokens) - 1)

        # Forward the whole sequence at once, building up the graph to the loss
        logits = gpt_sequence(config, tokens[:n])
        logp = log_softmax(logits)
        loss = -(logp[np.arange(n), tokens[1:n + 1]].sum()) / n # final average loss over the document sequence. May yours be low.

        # Backward the loss, calculating the gradients with respect to all model parameters
        zero_grads(config)
        loss.backward()

        # Adam optimizer update, with linear learning rate decay
        set_weights(config, adam.step(get_weights(config), get_grads(config), lr_scale=1 - step / num_steps))

        if verbose:
            print(f"step {step+1:4d} / {num_steps:4d} | loss {float(loss.data):.4f}", end='\r')

    if verbose:
        print()
    return config

# Machine Learning - Output
def tokens_to_text(tokens, token_type):
    return ('' if token_type == 'letter' else ' ').join(tokens)

def generate(config, num_samples=20, temperature=0.5, verbose=True, seed=None):
    """Sample from the model. Returns a list of decoded strings.

    `temperature` is in (0, 1] to control the "creativity" of generated text, low to high.
    """
    seed = 42 if seed is None else seed
    random.seed(seed)
    n_layer, block_size, vocab_size = config['n_layer'], config['block_size'], config['vocab_size']
    uchars, BOS, token_type = config['uchars'], config['BOS'], config['token_type']
    if verbose:
        print(f"Generating {num_samples} samples at T={temperature} with seed {seed}")

    samples = []
    for sample_idx in range(num_samples):
        keys, values = [[] for _ in range(n_layer)], [[] for _ in range(n_layer)]
        token_id = BOS
        sample = []
        for pos_id in range(block_size):
            logits = gpt(config, token_id, pos_id, keys, values)
            probs = softmax(logits / temperature)
            token_id = random.choices(range(vocab_size), weights=probs.tolist())[0]
            if token_id == BOS:
                break
            sample.append(uchars[token_id])
        text = tokens_to_text(sample, token_type)
        samples.append(text)
        if verbose:
            print(f"sample {sample_idx+1:2d}: {text}")
    return samples
