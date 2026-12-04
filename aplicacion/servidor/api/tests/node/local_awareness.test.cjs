const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const html = readFileSync(join(__dirname, '../../app/static/local-awareness.html'), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function run({ reduced = false, canvasAvailable = true } = {}) {
  const state = { running: false, removed: false, now: 0, draws: 0, canvasReads: 0 };
  const timers = new Map();
  const frames = new Map();
  const sceneEvents = new Map();
  const documentEvents = new Map();
  const motionEvents = new Map();
  let nextId = 1;
  const scene = {
    classList: { add: name => { state.running = name === 'running'; } },
    remove: () => { state.removed = true; },
    addEventListener: (event, callback) => sceneEvents.set(event, callback),
    removeEventListener: event => sceneEvents.delete(event),
  };
  const canvas = { getContext: () => canvasAvailable ? { fillRect: () => { state.draws++; } } : null };
  const motion = {
    matches: reduced,
    addEventListener: (event, callback) => motionEvents.set(event, callback),
    removeEventListener: event => motionEvents.delete(event),
  };
  vm.runInNewContext(script, {
    performance: { now: () => state.now },
    document: {
      getElementById: id => { if (id === 'cinematic') return scene; state.canvasReads++; return canvas; },
      addEventListener: (event, callback) => documentEvents.set(event, callback),
      removeEventListener: event => documentEvents.delete(event),
    },
    window: {
      innerWidth: 1280, innerHeight: 720,
      matchMedia: query => { assert.equal(query, '(prefers-reduced-motion: reduce)'); return motion; },
      setTimeout: (callback, delay) => { const id = nextId++; timers.set(id, { callback, at: state.now + delay }); return id; },
      clearTimeout: id => timers.delete(id),
      requestAnimationFrame: callback => { const id = nextId++; frames.set(id, callback); return id; },
      cancelAnimationFrame: id => frames.delete(id),
    },
  });
  function advanceTo(now) {
    for (const [id, timer] of [...timers].sort((a, b) => a[1].at - b[1].at)) {
      if (timer.at <= now && timers.has(id)) {
        state.now = timer.at;
        timers.delete(id);
        timer.callback();
      }
    }
    state.now = now;
  }
  return { state, scene, timers, frames, sceneEvents, documentEvents, motionEvents, advanceTo };
}

test('glitch stops at 2 seconds; scene ends only after the 5-second terminal', () => {
  const runState = run();
  const { state, frames, advanceTo, documentEvents, motionEvents } = runState;
  assert.equal(state.running, true);
  assert.ok(state.draws > 0);
  advanceTo(1999);
  assert.equal(frames.size, 1);
  advanceTo(2000);
  assert.equal(frames.size, 0);
  assert.equal(state.removed, false);
  advanceTo(6999);
  assert.equal(state.removed, false);
  advanceTo(7000);
  assert.equal(state.removed, true);
  assert.equal(documentEvents.size, 0);
  assert.equal(motionEvents.size, 0);
});

test('reduced motion skips both stages, drawing and timers', () => {
  const { state, timers, frames } = run({ reduced: true });
  assert.equal(state.running, false);
  assert.equal(state.canvasReads, 0);
  assert.equal(timers.size, 0);
  assert.equal(frames.size, 0);
});

test('switching to reduced motion cancels all work immediately', () => {
  const { state, motionEvents, timers, frames } = run();
  motionEvents.get('change')({ matches: true });
  assert.equal(state.removed, true);
  assert.equal(timers.size, 0);
  assert.equal(frames.size, 0);
});

test('Escape reveals the landing and leaves no animation work behind', () => {
  const { state, documentEvents, timers, frames } = run();
  documentEvents.get('keydown')({ key: 'Escape' });
  assert.equal(state.removed, true);
  assert.equal(timers.size, 0);
  assert.equal(frames.size, 0);
});

test('ending a child stage does not dismiss the whole sequence', () => {
  const { state, scene, sceneEvents } = run();
  const animationEnd = sceneEvents.get('animationend');
  animationEnd({ target: {}, animationName: 'glitch-end' });
  assert.equal(state.removed, false);
  animationEnd({ target: scene, animationName: 'scene-end' });
  assert.equal(state.removed, true);
});

test('missing canvas support still ends at the landing', () => {
  const { state, frames, advanceTo } = run({ canvasAvailable: false });
  assert.equal(frames.size, 0);
  advanceTo(7000);
  assert.equal(state.removed, true);
});
