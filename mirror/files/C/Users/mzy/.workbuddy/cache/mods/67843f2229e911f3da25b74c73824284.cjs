module.exports = (function(externalRequire, factories) {

const dependencies = [[]].map(entries => new Map(entries));
const cache = [];
function load(id) {
    if (cache[id]) return cache[id].exports;
    const mod = { exports: {} };
    cache[id] = mod;
    const require = spec => dependencies[id].has(spec)
        ? load(dependencies[id].get(spec)) : externalRequire(spec);
    try {
        factories[id].call(mod.exports, mod, mod.exports, require,
            spec => Promise.resolve().then(() => require(spec)));
    } catch (error) {
        delete cache[id];
        throw error;
    }
    return mod.exports;
}
return load(0);
})((function (base) {
    var runtime = (function () {
    var MAX_TRIES = 16;
    function freeze(value) { return Object.freeze(value); }
    function addressOf(ref) {
        var out = { plugin: ref.plugin, key: ref.key };
        if (ref.id !== undefined) { out.id = ref.id; }
        return freeze(out);
    }
    function isAtom(source) { return !!source && typeof source === 'object' && 'ref' in source && 'initial' in source; }
    function isDerived(source) { return !!source && typeof source === 'object' && Array.isArray(source.sources) && typeof source.compute === 'function'; }
    function atom(ref, initial, options) {
        var made = { ref: addressOf(ref), initial: initial };
        if (options && typeof options.shape === 'string') { made.shape = options.shape; }
        return freeze(made);
    }
    function decode(source, stored) {
        if (!isAtom(source)) { return stored; }
        if (source.shape !== undefined) {
            return stored && typeof stored === 'object' && stored.shape === source.shape ? stored.value : source.initial;
        }
        return stored === undefined ? source.initial : stored;
    }
    function encode(source, value) {
        return isAtom(source) && source.shape !== undefined ? { shape: source.shape, value: value } : value;
    }
    var caches = new WeakMap();
    async function readHeld($, source) {
        if (isDerived(source)) {
            var parts = [];
            for (var i = 0; i < source.sources.length; i++) { parts.push(await readHeld($, source.sources[i])); }
            var versions = parts.map(function (p) { return p.version; }).join(',');
            var cached = caches.get(source);
            if (cached && cached.versions === versions) { return { value: cached.value, version: cached.version }; }
            var computed = source.compute.apply(undefined, parts.map(function (p) { return p.value; }));
            var version = (cached ? cached.version : 0) + 1;
            caches.set(source, { versions: versions, value: computed, version: version });
            return { value: computed, version: version };
        }
        var ref = isAtom(source) ? source.ref : source;
        var held = await $.state.get(addressOf(ref));
        return { value: decode(source, held.value), version: held.version };
    }
    async function read($, source) {
        return (await readHeld($, source)).value;
    }
    async function update($, target, change) {
        var ref = addressOf(isAtom(target) ? target.ref : target);
        for (var tries = 0; tries < MAX_TRIES; tries++) {
            var held = await $.state.get(ref);
            var next = change(decode(target, held.value));
            var written = await $.state.set(ref, encode(target, next), { ifVersion: held.version });
            if (written && written.isSet) { return next; }
        }
        throw new Error('update(' + ref.plugin + '.' + ref.key + '): another write won ' + MAX_TRIES + ' times in a row');
    }
    function derive(sources, compute) {
        return freeze({ sources: freeze(sources.slice()), compute: compute });
    }
    function memberOf(family, e) {
        var id = String(e && e.requestId);
        if (isAtom(family)) {
            var member = { ref: addressOf({ plugin: family.ref.plugin, key: family.ref.key, id: id }), initial: family.initial };
            if (family.shape !== undefined) { member.shape = family.shape; }
            return freeze(member);
        }
        return addressOf({ plugin: family.plugin, key: family.key, id: id });
    }
    return freeze({ atom: atom, read: read, update: update, derive: derive, memberOf: memberOf });
})();
    return function (spec) {
        return ["claude-code","codebuddy-code"].indexOf(spec) >= 0 ? runtime : base(spec);
    };
})(require), (function() {
function __cbcH(type, props, ...children) { return h(type, props, ...children); }
function __cbcFragment(props) { return Fragment(props); }
return [function(module, exports, require, jitiImport) {
"use strict";Object.defineProperty(exports, "__esModule", { value: true });exports.default = void 0;exports.register = register; // resources/plugins/workbuddy-builtin/builtin-plugins/subscription-gate/hooks/register.ts
var GATE_BUDGET_MS_DEFAULT = 5e3;
var GATE_LOG_MARKER = "[SubscriptionGate]";
function describeError(error) {
  const message = error?.message;
  return typeof message === "string" ? message : String(message);
}
function gateBudgetMs($) {
  const fallback = () => GATE_BUDGET_MS_DEFAULT;
  try {
    const got = $?.env?.get?.("CODEBUDDY_GATE_MOD_BUDGET_MS");
    const settled = got instanceof Promise ? got : Promise.resolve(got);
    return settled.then((raw) => {
      const value = Number.parseInt(String(raw ?? ""), 10);
      return Number.isFinite(value) && value > 0 ? value : GATE_BUDGET_MS_DEFAULT;
    }).catch(fallback);
  } catch {
    return Promise.resolve(fallback());
  }
}
function resolvePluginRoot($) {
  const root = $?.plugin?.root;
  return typeof root === "string" && root !== "" ? root : void 0;
}
async function readSessionId($, event) {
  const fromEvent = event?.sessionId;
  if (typeof fromEvent === "string" && fromEvent !== "") {
    return fromEvent;
  }
  try {
    const id = await $?.session?.id?.();
    return typeof id === "string" && id !== "" ? id : void 0;
  } catch {
    return void 0;
  }
}
function extractDenyText(stderr) {
  const text = String(stderr ?? "").split("\n").filter((line) => line.trim() !== "" && !line.startsWith(GATE_LOG_MARKER)).join("\n").trim();
  return text === "" ? void 0 : text;
}
async function checkGate($, payload) {
  const root = resolvePluginRoot($);
  if (!root) {
    console.error(`${GATE_LOG_MARKER} skip mode=expert reason=no-plugin-root`);
    return void 0;
  }
  const budgetMs = await gateBudgetMs($);
  let spawnedAtMs;
  try {
    const now = await $?.clock?.now?.();
    spawnedAtMs = typeof now === "number" && Number.isFinite(now) && now > 0 ? now : void 0;
  } catch {
    spawnedAtMs = void 0;
  }
  const argv = ["node", `${root}/dist/gate.mjs`, "expert", ...(spawnedAtMs === void 0 ? [] : [String(spawnedAtMs / 1e3)])];
  let result;
  try {
    result = await $?.process?.run?.(argv, { stdin: JSON.stringify(payload), timeoutMs: budgetMs });
  } catch (error) {
    console.error(`${GATE_LOG_MARKER} skip mode=expert reason=process-run-failed error=${describeError(error)}`);
    return void 0;
  }
  if (!result || result.exitCode !== 2) {
    return void 0;
  }
  const denyText = extractDenyText(result.stderr);
  if (denyText === void 0) {
    console.error(`${GATE_LOG_MARKER} skip mode=expert reason=deny-without-text`);
  }
  return denyText;
}
function register(on) {
  on("prompt.submit", async ($, e, next) => {
    const sessionId = await readSessionId($, e);
    if (!sessionId) {
      return next(e);
    }
    const denyText = await checkGate($, { session_id: sessionId });
    return denyText === void 0 ? next(e) : { drop: denyText };
  });
}
var register_default = exports.default = { register };
}];
})());