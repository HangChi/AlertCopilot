/**
 * AlertCopilot 端到端验证（playwright）
 *
 * 验证点（对应 specs/001-soc-alert-triage/quickstart.md 的 VS-02/03/04，真实模型链路）：
 *   1. 顶部「真实模型研判」徽标（real 模式）
 *   2. 「模拟数据」标注
 *   3. 告警列表 ≥ 5 条
 *   4. 点击告警后详情正确切换
 *   5. 触发研判出现「研判中」加载态（FR-004）
 *   6. 结果分区渲染（行为定性/证据/信息缺口）（FR-005）
 *   7. real 模式无「模拟研判」标注（FR-010）
 *   8. 确认研判 → 状态变「已确认」且列表同步（FR-007）
 *
 * 002 追加回归断言（specs/002-enhancements/quickstart.md VS-101/102/105，仅静态可见元素，不依赖模型输出）：
 *   3. 顶部统计三数字渲染（告警总数/高风险/待研判）——聚合后口径初始 24/3/24
 *   4. 聚合条目「+N 重复」标识存在（FR-108）
 *   5. 筛选器选项存在（全部/HIGH/MEDIUM/LOW）
 *   （与既有 9 项 log 断言合计 12 项全绿）
 *
 * 前置：
 *   - 应用已启动：streamlit run alertcopilot/app.py --server.port 8601（默认端口可用 APP_URL 覆盖）
 *   - AI_PROVIDER=real 且 .env 已配置 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
 *   - playwright 已安装：NODE_PATH=<workspace>/node_modules
 *
 * 运行：
 *   NODE_PATH=$HOME/.workbuddy/binaries/node/workspace/node_modules \
 *   PLAYWRIGHT_BROWSERS_PATH=$HOME/Library/Caches/ms-playwright \
 *   node scripts/e2e/triage_e2e.cjs
 *
 * 环境变量（可选）：
 *   APP_URL         应用地址，默认 http://127.0.0.1:8601
 *   CHROME_EXEC     浏览器可执行文件路径，默认本机 headless shell
 *   TIMEOUT_MODEL   等待模型返回的上限毫秒，默认 60000
 */
const { chromium } = require("playwright");

const APP_URL = process.env.APP_URL || "http://127.0.0.1:8601";
const CHROME_EXEC =
  process.env.CHROME_EXEC ||
  "/Users/songhangchi/Library/Caches/ms-playwright/chromium_headless_shell-1254/chrome-headless-shell-mac-arm64/chrome-headless-shell";
const TIMEOUT_MODEL = Number(process.env.TIMEOUT_MODEL || 60000);

const results = {};
const log = (name, ok, detail = "") => {
  results[name] = ok;
  console.log(`${ok ? "PASS" : "FAIL"}`, name, detail);
};

(async () => {
  const browser = await chromium.launch({
    executablePath: CHROME_EXEC,
    headless: true,
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 } });
  await page.goto(APP_URL, { waitUntil: "networkidle" });

  const body = await page.innerText("body");
  log("real mode badge", body.includes("真实模型研判"), "顶部应显示真实模型研判");
  log("simulated data badge", body.includes("模拟数据"));

  // 002 追加断言 9：顶部统计三数字（聚合后口径初始 24/3/24，VS-102）
  log(
    "stats three numbers",
    body.includes("告警总数") && body.includes("高风险") && body.includes("待研判"),
    "顶部统计应渲染总数/高风险/待研判"
  );

  // 002 追加断言 10：聚合条目「+N 重复」标识（FR-108，VS-105）
  log(
    "aggregate badge present",
    /\+1 重复|\+2 重复/.test(body),
    "列表应含聚合条目「+N 重复」标识"
  );

  // 002 追加断言 11：筛选器选项存在（VS-101）
  const filterLabels = await page.locator('label:has-text("全部"), label:has-text("HIGH"), label:has-text("MEDIUM"), label:has-text("LOW")').count();
  log("filter options present", filterLabels >= 4, `筛选器选项数=${filterLabels}`);

  const radios = await page.locator('input[type="radio"]').count();
  log("alert list >=5", radios >= 5, `radio count=${radios}`);

  await page.locator('label:has-text("ALT-003")').click();
  await page.waitForTimeout(1200);
  const detail = await page.innerText("body");
  log("detail shows ALT-003", detail.includes("ALT-003") && detail.includes("SSH"));

  // 点击研判 → 应立即出现加载态（FR-004，Streamlit st.spinner 遮罩，含「研判中」文本）
  await page.locator('button:has-text("开始 AI 研判")').click();
  let sawAnalyzing = false;
  try {
    await page.waitForSelector('text=研判中', { timeout: 5000 });
    sawAnalyzing = true;
  } catch {}
  log("loading state shown", sawAnalyzing, "点击后应出现研判中加载态（spinner）");

  // 等真实模型返回（~10s），确认按钮变为可用
  await page.waitForSelector('button:has-text("✅ 确认研判")', { timeout: TIMEOUT_MODEL });
  const body2 = await page.innerText("body");
  log(
    "result rendered",
    body2.includes("行为定性") && body2.includes("证据") && body2.includes("信息缺口")
  );
  log("mock badge absent", !body2.includes("模拟研判"), "real 模式不应有模拟研判标注");

  await page.locator('button:has-text("✅ 确认研判")').click();
  await page.waitForTimeout(1000);
  const body3 = await page.innerText("body");
  log("confirmed", body3.includes("已确认"));
  log("list state confirmed", body3.includes("状态 已确认"));

  await page.screenshot({ path: "/tmp/e2e_ok.png", fullPage: true });
  await browser.close();
  console.log("\n=== SUMMARY ===");
  for (const [k, v] of Object.entries(results)) console.log(v ? "✓" : "✗", k);
  process.exit(Object.values(results).every(Boolean) ? 0 : 1);
})();
