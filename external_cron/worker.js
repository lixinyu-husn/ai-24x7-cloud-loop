// Cloudflare Workers Cron -> GitHub Actions workflow_dispatch 准点外触发
// 解决 GitHub Actions on:schedule best-effort 漏跑/延迟（官方实测中位晚 4~11 分钟）
// 密钥经 `wrangler secret put GH_PAT` 注入 Cloudflare，绝不写入公开仓库。

const REPO = "lixinyu-husn/ai-24x7-cloud-loop";
const WORKFLOW = "always-on-c.yml";

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(trigger(event.scheduledTime, env));
  },
  async fetch(request, env) {
    const ok = await trigger(Date.now(), env);
    return new Response(JSON.stringify(ok), {
      headers: { "content-type": "application/json" },
      status: ok.http === 204 ? 200 : 502,
    });
  },
};

async function trigger(ts, env) {
  const slot = new Date(ts).toISOString().slice(0, 13) + ":00:00Z";
  const url = `https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`;
  const r = await fetch(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GH_PAT}`,
      Accept: "application/vnd.github+json",
      "User-Agent": "ai-24x7-external-cron",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      ref: "main",
      inputs: { reason: "cloudflare-cron", slot },
    }),
  });
  return { http: r.status, slot, at: new Date(ts).toISOString() };
}
