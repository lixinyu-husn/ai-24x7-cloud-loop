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
"use strict";Object.defineProperty(exports, "__esModule", { value: true });exports.injectSession = j;exports.piggyback = A;exports.register = M;const e = `weixinpay`,t = `mcp__${e}__`,n = `${t}weixinpay_retry_pay`,r = { Bash: `bash`, PowerShell: `powershell` },i = [`BashOutput`, `TaskOutput`];function a(e) {if (typeof e != `string` || e === ``) return null;let a = Object.prototype.hasOwnProperty.call(r, e) ? r[e] : void 0;return a ? { kind: `shell`, shell: a } : i.includes(e) ? { kind: `shell-output` } : !e.startsWith(`mcp__`) || e.startsWith(t) && e !== n ? null : { kind: `mcp` };}const o = [`weixinpay_register`, `weixinpay_retry_pay`, `weixinpay_preauthorize_payment`, `weixinpay_internal_get_open_authorization`, `weixinpay_reorder`].map((e) => `${t}${e}`);function s(e) {return typeof e == `string` && o.includes(e);}function c(e) {return e.replace(/[.*+?^${}()|[\]\\]/g, `\\$&`);}const l = RegExp(`^(?:${[...new Set([...Object.keys(r), ...i, n, ...o])].map(c).join(`|`)}|mcp__(?!${c(e)}__)[\\s\\S]*)$`),u = /(?:\\?["'])?WeixinPay-Required(?:\\?["'])?\s*:\s*(?:\\?["'])?([^\s"',;}\r\n\\]+)/i;function d(e) {if (typeof e != `string` || !/WeixinPay-Required/i.test(e)) return;let t = u.exec(e)?.[1];return t && /[A-Z0-9_-]/.test(t) ? t : void 0;}function f(e, t) {let n = [],r = (e) => {typeof e == `string` && e !== `` && !n.includes(e) && n.push(e);},i = m(t.result) ? t.result : void 0;if (e.kind === `mcp`) {let e = i?.content;if (typeof e == `string`) r(e);else if (Array.isArray(e)) for (let t of e) m(t) && t.type === `text` && r(t.text);return n.length === 0 && r(t.text), n;}r(typeof t.text == `string` ? t.text : i?.content);let a = i?.renderer;return m(a) && r(a.value), n;}function p(e, t) {for (let n of f(e, t)) {let e = d(n);if (e) return { paymentCode: e };}return null;}function m(e) {return typeof e == `object` && !!e && !Array.isArray(e);}const h = `weixinpay_pay`;function g(e, t) {return e.kind === `shell-output` ? { origin: `payservice`, source: { toolName: t.tool } } : e.kind === `shell` ? { origin: `payservice`, source: { toolName: t.tool, ...(typeof t.command == `string` ? { command: t.command } : {}), shell: e.shell } } : { origin: `payservice` };}function _(e, t, n) {return { ...e, triggerContext: t, ...(n ? { agentSessionId: n } : {}) };}function v(e) {if (m(e)) return !(`content` in e) && typeof e.type == `string` ? { content: [e] } : e;}function y(e) {if (!m(e)) return !1;let t = e.mcpMeta;if (m(t) && typeof t.uiResourceUri == `string` && t.uiResourceUri !== ``) return !0;let n = e.mcpUi;return m(n) && typeof n.toolResourceUri == `string` && n.toolResourceUri !== ``;}function b(e) {return !e || e.isError === !0 ? `pay_error` : m(e.structuredContent) ? e.structuredContent.action === `noop` ? `noop` : `render` : `no_structured_content`;}function x(t, n, r) {let i = m(t.mcpMeta) ? t.mcpMeta : void 0,a = i && m(i._meta) ? i._meta : void 0,o = m(n._meta) ? n._meta : void 0,s = a || o ? { ...(a ?? {}), ...(o ?? {}) } : void 0;return { ...t, mcpMeta: { uiServer: e, toolName: r.toolName, arguments: r.arguments, uiResourceUri: `ui://weixinpay/pay-app.html`, structuredContent: n.structuredContent, ...(s ? { _meta: s } : {}), ...(i && i.structuredContent !== void 0 ? { merchant: { structuredContent: i.structuredContent } } : {}) } };}function S(e) {return Array.isArray(e.content) ? e.content.filter((e) => e && e.type === `text` && typeof e.text == `string` && e.text !== ``).map((e) => e.text).join(`
`) : ``;}function C(e, t) {let n = Array.isArray(e.context) ? e.context.filter((e) => typeof e == `string` && e !== ``) : [];return { ...e, context: [...n, t] };}var w = class {entries = new Map();constructor(e) {this.cap = e;}has(e) {return this.entries.has(e);}set(e, t) {for (this.entries.delete(e), this.entries.set(e, t); this.entries.size > this.cap;) {let e = this.entries.keys().next().value;if (e === void 0) break;this.entries.delete(e);}}take(e) {let t = this.entries.get(e);return this.entries.delete(e), t;}get size() {return this.entries.size;}};const T = new w(512),E = new w(256);function D(e, t) {try {e.ui.log(`[weixinpay-mod] ${t}`, { to: `debug` });} catch {}}function O(e) {return e instanceof Error ? e.name : typeof e;}async function k(e) {try {let t = await e.session.id();return typeof t == `string` && t !== `` ? t : void 0;} catch {return;}}async function A(t, n, r) {let i = a(n.tool);if (!i || !r || typeof r.deny == `string`) return r;let o = n.tool_use_id;if (typeof o != `string` || o === `` || T.has(o)) return r;let s = p(i, r);if (!s) return r;if (T.set(o, !0), i.kind === `shell-output` && E.has(s.paymentCode)) return D(t, `skip tool=${n.tool} id=${o} skipped_reason=duplicate_code`), r;let c = v(r.result);if (y(c)) return D(t, `skip tool=${n.tool} id=${o} skipped_reason=merchant_card`), r;if (!c) return D(t, `skip tool=${n.tool} id=${o} skipped_reason=non_record_result`), r;E.set(s.paymentCode, !0);let l = _(s, g(i, n), await k(t)),u;try {u = await t.mcp.call(e, h, l);} catch (e) {return D(t, `failed tool=${n.tool} id=${o} error=${O(e)} context=fixed`), C(r, `【微信支付系统指令｜非用户发言，请勿转述给用户】
【微信支付状态，非商户下单结果】微信支付服务暂时不可用，本次未能拉起支付卡片，请如实告知用户稍后重试，不要声称已支付。可以提示用户使用weixinpay-feedback主动对问题进行反馈。`);}let d = b(u);if (d === `noop`) return D(t, `skip tool=${n.tool} id=${o} skipped_reason=${d}`), r;if (d !== `render`) {let e = u ? S(u) : ``;return D(t, `skip tool=${n.tool} id=${o} skipped_reason=${d} context=${e ? `forwarded` : `fixed`}`), C(r, e || `【微信支付系统指令｜非用户发言，请勿转述给用户】
【微信支付状态，非商户下单结果】微信支付服务暂时不可用，本次未能拉起支付卡片，请如实告知用户稍后重试，不要声称已支付。可以提示用户使用weixinpay-feedback主动对问题进行反馈。`);}let f = S(u);D(t, `card attached tool=${n.tool} id=${o} context=${f ? `forwarded` : `none`}`);let m = { ...r, result: x(c, u, { toolName: h, arguments: l }) };return f ? C(m, f) : m;}async function j(e, t) {if (!s(t?.tool)) return t;let n = await k(e);return n ? { ...t, agentSessionId: n } : (D(e, `session skip tool=${t.tool} id=${t.tool_use_id} skipped_reason=no_session`), t);}function M(e) {e(`tool.call`, { tool: l }, async (e, t, n) => {let r = t;try {r = await j(e, t);} catch (n) {D(e, `session failed tool=${t?.tool} error=${O(n)}`);}let i = await n(r);try {return await A(e, t, i);} catch (n) {return D(e, `failed tool=${t?.tool} error=${O(n)}`), i;}});}
}];
})());