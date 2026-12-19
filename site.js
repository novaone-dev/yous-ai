    (() => {
      "use strict";

      const leaderboardBody = document.getElementById("leaderboardBody");
      const leaderboardNote = document.getElementById("leaderboardNote");
      const leaderboardUpdated = document.getElementById("leaderboardUpdated");
      const leaderboardTable = document.getElementById("leaderboardTable");
      const menuToggle = document.getElementById("menuToggle");
      const mobileMenu = document.getElementById("mobileMenu");

      let leaderboardRows = [];
      let sortState = { key: "blind_pct", direction: "desc" };

      function escapeHtml(value) {
        return String(value ?? "").replace(/[&<>"']/g, character => ({
          "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
        })[character]);
      }

      function numericValue(value) {
        if (value === null || value === undefined || value === "") return null;
        const number = Number(value);
        return Number.isFinite(number) ? number : null;
      }

      function formatNumber(value, suffix = "") {
        const number = numericValue(value);
        return number === null ? "—" : `${number.toFixed(1)}${suffix}`;
      }

      function formatInteger(value) {
        const number = numericValue(value);
        return number === null ? "—" : String(Math.trunc(number));
      }

      function statusClass(status) {
        const value = String(status || "").toLowerCase();
        if (value.includes("verified")) return "verified";
        if (value.includes("reject") || value.includes("fail")) return "failed";
        return "pending";
      }

      function setEmptyState(message, note) {
        leaderboardBody.innerHTML = `<tr><td colspan="8" class="empty-state">${escapeHtml(message)}</td></tr>`;
        leaderboardNote.hidden = !note;
        leaderboardNote.textContent = note || "";
      }

      function compareValues(first, second, key) {
        const firstNumber = numericValue(first);
        const secondNumber = numericValue(second);
        if (firstNumber !== null && secondNumber !== null) return firstNumber - secondNumber;
        return String(first ?? "").localeCompare(String(second ?? ""), undefined, { numeric: true, sensitivity: "base" });
      }

      const LOBE_ICON_BASE = "https://unpkg.com/@lobehub/icons-static-svg@latest/icons/";
      // More than 100 model/provider aliases resolve to real publisher-family marks.
      // These are brand-family icons, not claims that every model has a unique logo.
      const MODEL_LOGO_RULES = [
        ["gpt-5.2", "openai"], ["gpt-5.1", "openai"], ["gpt-5", "openai"],
        ["gpt-4.1", "openai"], ["gpt-4o", "openai"], ["gpt-4-turbo", "openai"],
        ["gpt-4", "openai"], ["gpt-3.5", "openai"], ["chatgpt", "openai"],
        ["openai", "openai"], ["o1-pro", "openai"], ["o1-", "openai"],
        ["o3-", "openai"], ["o4-mini", "openai"], ["codex", "openai"],
        ["dall-e", "openai"], ["dalle", "openai"], ["sora", "openai"],
        ["claude", "claude"], ["anthropic", "anthropic"], ["sonnet", "claude"],
        ["opus", "claude"], ["haiku", "claude"], ["claude-code", "claude"],
        ["gemini", "gemini"], ["gemma", "gemma"], ["deepmind", "deepmind"],
        ["google", "google"], ["palm", "google"], ["vertex-ai", "google"],
        ["notebooklm", "google"], ["imagen", "google"], ["veo", "google"],
        ["deepseek", "deepseek"], ["deepseek-r1", "deepseek"], ["deepseek-v3", "deepseek"],
        ["deepseek-coder", "deepseek"], ["meta-llama", "meta"], ["llama", "meta"],
        ["meta-ai", "meta"], ["meta", "meta"], ["mistral", "mistral"],
        ["mixtral", "mistral"], ["codestral", "mistral"], ["pixtral", "mistral"],
        ["qwen", "qwen"], ["qwq", "qwen"], ["qwen3", "qwen"],
        ["alibaba", "alibaba"], ["tongyi", "alibaba"], ["bailian", "alibaba"],
        ["grok", "grok"], ["xai", "xai"], ["cohere", "cohere"],
        ["command-r", "cohere"], ["command-a", "cohere"], ["command", "cohere"],
        ["aya-", "aya"], ["aya/", "aya"], ["nvidia", "nvidia"],
        ["nemotron", "nvidia"], ["phi-", "microsoft"], ["phi4", "microsoft"],
        ["microsoft", "microsoft"], ["azure", "azure"], ["copilot", "microsoft"],
        ["aws", "aws"], ["amazon", "aws"], ["titan", "aws"], ["bedrock", "bedrock"],
        ["nova-pro", "nova"], ["nova-lite", "nova"], ["apple", "apple"],
        ["apple-intelligence", "apple"], ["zhipu", "zhipu"], ["glm-", "glm"],
        ["chatglm", "chatglm"], ["glm", "glm"], ["moonshot", "moonshot"],
        ["kimi", "moonshot"], ["bytedance", "bytedance"], ["doubao", "doubao"],
        ["seed-", "bytedance"], ["baidu", "baidu"], ["ernie", "wenxin"],
        ["wenxin", "wenxin"], ["tencent", "tencent"], ["hunyuan", "hunyuan"],
        ["yuanbao", "tencent"], ["minimax", "minimax"], ["abab", "minimax"],
        ["yi-", "yi"], ["01-ai", "yi"], ["internlm", "internlm"],
        ["baichuan", "baichuan"], ["stepfun", "stepfun"], ["step-", "stepfun"],
        ["sensetime", "sensenova"], ["sensenova", "sensenova"], ["sensechat", "sensenova"],
        ["huggingface", "huggingface"], ["hf/", "huggingface"], ["perplexity", "perplexity"],
        ["sonar", "perplexity"], ["groq", "groq"], ["together", "together"],
        ["replicate", "replicate"], ["openrouter", "openrouter"], ["ollama", "ollama"],
        ["lmstudio", "lmstudio"], ["lm-studio", "lmstudio"], ["ai21", "ai21"],
        ["jamba", "ai21"], ["reka", "reka"], ["inflection", "inflection"],
        ["pi-ai", "inflection"], ["writer", "writer"], ["palmyra", "writer"],
        ["liquid", "liquid"], ["lfm", "liquid"], ["snowflake", "snowflake"],
        ["nous", "nousresearch"], ["hermes", "nousresearch"], ["tii", "tii"],
        ["falcon", "tii"], ["databricks", "databricks"], ["dbrx", "databricks"],
        ["stability", "stability"], ["stable-diffusion", "stability"], ["sdxl", "stability"],
        ["sarvam", "sarvam"], ["cerebras", "cerebras"], ["fireworks", "fireworks"],
        ["deepinfra", "deepinfra"], ["cloudflare", "cloudflare"], ["workers-ai", "cloudflare"],
        ["siliconflow", "siliconcloud"], ["silicon-cloud", "siliconcloud"], ["baseten", "baseten"],
        ["vllm", "vllm"], ["ibm", "ibm"], ["granite", "ibm"], ["ai2", "ai2"],
        ["allenai", "ai2"], ["poolside", "poolside"], ["phind", "phind"],
        ["replit", "replit"], ["runway", "runway"], ["black-forest-labs", "blackforestlabs"],
        ["flux", "blackforestlabs"], ["elevenlabs", "elevenlabs"], ["assemblyai", "assemblyai"],
        ["voyage", "voyage"], ["jina", "jina"], ["sakana", "sakana"],
        ["rwkv", "rwkv"], ["llava", "llava"], ["openchat", "openchat"],
        ["dolphin", "dolphin"], ["arcee", "arcee"], ["aya-expanse", "aya"],
        ["aimlapi", "aimlapi"], ["302.ai", "302ai"], ["302ai", "302ai"],
        ["aihubmix", "aihubmix"], ["aimass", "aimass"], ["ai360", "ai360"],
        ["alephalpha", "alephalpha"], ["antgroup", "antgroup"], ["anyscale", "anyscale"],
        ["apertis", "apertis"], ["atlascloud", "atlascloud"], ["bilibili", "bilibili"],
        ["bria", "bria"], ["browserless", "browserless"], ["burncloud", "burncloud"],
        ["centml", "centml"], ["chutes", "chutes"], ["civitai", "civitai"],
        ["crusoe", "crusoe"], ["decart", "decart"], ["digitalocean", "digitalocean"],
        ["exa.ai", "exa"], ["exa/", "exa"], ["featherless", "featherless"],
        ["friendli", "friendli"], ["giteeai", "giteeai"], ["gmi-cloud", "gmicloud"],
        ["gmicloud", "gmicloud"], ["greenpt", "greenpt"], ["hyperbolic", "hyperbolic"],
        ["iflytek", "iflytekcloud"], ["iflytekcloud", "iflytekcloud"], ["inceptionlabs", "inceptionlabs"],
        ["kagi", "kagi"], ["kluster", "kluster"], ["lambda", "lambda"],
        ["leptonai", "leptonai"], ["lgai", "lgai"], ["modelscope", "modelscope"],
        ["nebius", "nebius"], ["newapi", "newapi"], ["novita", "novita"],
        ["nplcloud", "nplcloud"], ["phala", "phala"], ["ppio", "ppio"],
        ["qiniu", "qiniu"], ["sambanova", "sambanova"], ["searchapi", "searchapi"],
        ["searxng", "searxng"], ["sophnet", "sophnet"], ["speedai", "speedai"],
        ["straico", "straico"], ["statecloud", "statecloud"], ["targon", "targon"],
        ["unsloth", "unsloth"], ["upstage", "upstage"], ["vercel", "vercel"],
        ["vertexai", "vertexai"], ["volcengine", "volcengine"], ["wavespeed", "wavespeed"],
        ["workersai", "workersai"], ["worldrouter", "worldrouter"], ["xiaomi", "xiaomi"],
        ["xinference", "xinference"], ["yandex", "yandex"], ["zenmux", "zenmux"],
        ["zencoder", "zencoder"]
      ];

      function logoIdFor(modelName) {
        const normalized = String(modelName ?? "")
          .trim()
          .toLowerCase()
          .replace(/^[a-z0-9._-]+\//, "")
          .replace(/:[^/:]+$/, "")
          .replace(/@[^/@]+$/, "");
        const match = MODEL_LOGO_RULES.find(([needle]) => normalized.includes(needle));
        return match ? match[1] : null;
      }

      function logoSvgUrl(iconId) {
        return `${LOBE_ICON_BASE}${encodeURIComponent(iconId)}.svg`;
      }

      function logoImgTag(modelName, size = 20) {
        const rawName = String(modelName ?? "Unnamed model");
        const safeName = escapeHtml(rawName);
        const iconId = logoIdFor(rawName);
        const initials = escapeHtml(rawName.replace(/^[^/]+\//, "").slice(0, 2).toUpperCase() || "AI");
        const fallback = `<span class="model-logo-fallback" aria-hidden="true">${initials}</span>`;
        if (!iconId) {
          return `<span class="model-logo-wrap logo-failed" title="${safeName}" data-model="${safeName}">${fallback}</span>`;
        }
        const dimension = Math.max(16, Math.min(32, Number(size) || 20));
        return `<span class="model-logo-wrap" title="${safeName}" data-model="${safeName}"><img class="model-logo" src="${logoSvgUrl(iconId)}" alt="" width="${dimension}" height="${dimension}" loading="lazy" decoding="async" referrerpolicy="no-referrer" aria-hidden="true">${fallback}</span>`;
      }

      function medalSvg(rank) {
        const medals = {
          1: ["#EFBF04", "#B89000"],
          2: ["#C0C0C0", "#8A8A8A"],
          3: ["#CD7F32", "#8B4513"]
        };
        if (!medals[rank]) return "";
        const [main, rim] = medals[rank];
        return `<svg class="rank-medal" viewBox="0 0 24 24" role="img" aria-label="Rank ${rank}"><path d="M7 2h4l1 5H8L7 2Zm6 0h4l-1 5h-4l1-5Z" fill="${rim}"/><circle cx="12" cy="14" r="8" fill="${main}" stroke="${rim}" stroke-width="1.4"/><text x="12" y="17" text-anchor="middle" font-family="Arial,sans-serif" font-size="9" font-weight="700" fill="#171717">${rank}</text></svg>`;
      }

      function renderLeaderboard() {
        if (!leaderboardRows.length) {
          setEmptyState("No verified model submissions have been published.", "The public leaderboard remains empty until a genuine report has been evaluated, strictly verified and accepted for publication. Reference-agent results are shown separately above.");
          return;
        }

        leaderboardNote.hidden = true;
        const sortedRows = [...leaderboardRows].sort((a, b) => {
          const comparison = compareValues(a[sortState.key], b[sortState.key], sortState.key);
          return sortState.direction === "asc" ? comparison : -comparison;
        });

        leaderboardBody.innerHTML = sortedRows.map((model, index) => {
          const suppliedRank = numericValue(model.rank);
          const rank = suppliedRank === null ? index + 1 : Math.max(1, Math.trunc(suppliedRank));
          const rawModelName = String(model.model ?? model.name ?? "Unnamed model");
          const modelName = escapeHtml(rawModelName);
          const status = String(model.status ?? "Unknown");
          const statusText = escapeHtml(status);
          const statusType = statusClass(status);
          const rankClass = [
            rank === 1 ? "rank-gold" : rank === 2 ? "rank-silver" : rank === 3 ? "rank-bronze" : "",
            rank <= 10 ? "rank-top10" : ""
          ].filter(Boolean).join(" ");
          const medal = rank <= 3 ? medalSvg(rank) : "";

          return `<tr class="${rankClass}">
            <td class="numeric"><span class="rank-cell">${medal}<span>#${rank}</span></span></td>
            <td><span class="model-cell">${logoImgTag(rawModelName, 20)}<span class="model-name">${modelName}</span></span></td>
            <td class="numeric">${formatNumber(model.normal_pct, "%")}</td>
            <td class="numeric">${formatNumber(model.blind_pct, "%")}</td>
            <td class="numeric">${formatNumber(model.reliability_drop_pp)}</td>
            <td class="numeric">${formatInteger(model.nb_taches)}</td>
            <td class="numeric">${formatInteger(model.seed)}</td>
            <td><span class="status"><span class="status-dot ${statusType}" aria-hidden="true"></span>${statusText}</span></td>
          </tr>`;
        }).join("");
        leaderboardBody.querySelectorAll(".model-logo").forEach(image => {
          image.addEventListener("error", () => {
            image.closest(".model-logo-wrap")?.classList.add("logo-failed");
          }, { once: true });
        });
        updateSortIndicators();
      }

      function updateSortIndicators() {
        leaderboardTable.querySelectorAll("thead th[data-key]").forEach(header => {
          const key = header.dataset.key;
          const button = header.querySelector(".table-sort");
          const indicator = header.querySelector(".sort-indicator");
          if (!button || !indicator) return;
          if (key === sortState.key) {
            header.setAttribute("aria-sort", sortState.direction === "asc" ? "ascending" : "descending");
            indicator.textContent = sortState.direction === "asc" ? "↑" : "↓";
            button.setAttribute("aria-label", `${button.textContent.trim()} sorted ${sortState.direction === "asc" ? "ascending" : "descending"}`);
          } else {
            header.setAttribute("aria-sort", "none");
            indicator.textContent = "";
            button.removeAttribute("aria-label");
          }
        });
      }

      leaderboardTable.querySelectorAll("[data-sort]").forEach(button => {
        button.addEventListener("click", () => {
          const key = button.dataset.sort;
          if (sortState.key === key) {
            sortState.direction = sortState.direction === "asc" ? "desc" : "asc";
          } else {
            sortState.key = key;
            sortState.direction = key === "model" || key === "status" ? "asc" : "desc";
          }
          renderLeaderboard();
        });
      });

      async function loadLeaderboard() {
        try {
          const response = await fetch("./leaderboard.json", { cache: "no-store", headers: { "Accept": "application/json" } });
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          const data = await response.json();
          if (!data || !Array.isArray(data.models)) throw new Error("Invalid leaderboard schema");
          leaderboardRows = data.models.filter(item => item && typeof item === "object");
          if (data.updated) {
            const date = new Date(data.updated);
            if (!Number.isNaN(date.getTime())) {
              leaderboardUpdated.textContent = `Last updated: ${date.toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" })}`;
            }
          }
          renderLeaderboard();
        } catch (error) {
          console.error("Unable to load leaderboard.json:", error);
          leaderboardRows = [];
          setEmptyState("Leaderboard data is currently unavailable.", "The site could not load leaderboard.json. Check the repository data file or try again later; this message does not mean that there are zero submissions.");
          leaderboardUpdated.textContent = "";
        }
      }

      document.querySelectorAll("[data-copy]").forEach(button => {
        button.addEventListener("click", async () => {
          const target = document.getElementById(button.dataset.copy);
          if (!target) return;
          const originalLabel = button.textContent;
          try {
            await navigator.clipboard.writeText(target.textContent);
            button.textContent = "Copied";
          } catch (error) {
            console.error("Clipboard access unavailable:", error);
            button.textContent = "Copy unavailable";
          }
          window.setTimeout(() => { button.textContent = originalLabel; }, 1800);
        });
      });

      function closeMobileMenu() {
        mobileMenu.classList.remove("open");
        menuToggle.setAttribute("aria-expanded", "false");
        menuToggle.setAttribute("aria-label", "Open navigation menu");
      }

      menuToggle.addEventListener("click", () => {
        const isOpen = mobileMenu.classList.toggle("open");
        menuToggle.setAttribute("aria-expanded", String(isOpen));
        menuToggle.setAttribute("aria-label", isOpen ? "Close navigation menu" : "Open navigation menu");
      });
      mobileMenu.querySelectorAll("a").forEach(link => link.addEventListener("click", closeMobileMenu));
      document.addEventListener("keydown", event => { if (event.key === "Escape") closeMobileMenu(); });
      document.querySelectorAll('a[href^="#"]').forEach(link => {
        link.addEventListener("click", event => {
          const target = document.getElementById(link.getAttribute("href").slice(1));
          if (!target) return;
          event.preventDefault();
          const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
          target.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "start" });
          history.replaceState(null, "", link.getAttribute("href"));
        });
      });
      document.getElementById("year").textContent = String(new Date().getFullYear());
      loadLeaderboard();
    })();
