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
 *   6. 聚合展开/明细/查看/折叠（FR-109/110，VS-105 场景 2/3 浏览器自动化补齐）：
 *      点击「展开」→ 组内重复明细出现（ALT-028/ALT-029）；点击明细「查看」→ 详情区切换为该重复告警
 *      （只切 current_alert_id，零状态迁移）；点击「折叠」→ 明细消失、详情区保持
 *   （与既有 12 项 log 断言合计 18 项主链路全绿；MOCK/INJECT 可选链路另计）
 *
 * 003 追加回归断言（specs/003-attack-mapping/quickstart.md VS-301/VS-302，SC-305）：
 *   主链路（real）：结果区「ATT&CK 技术映射」分区恒在（只断言静态标题，不断言模型输出的技术 ID）
 *   MOCK 链路（MOCK_APP_URL 提供时）：ssh → T1110 / T1110.001 / Credential Access；
 *     良性（ALT-017）→ 「良性行为，不映射攻击技术」占位说明
 *
 * 004 追加回归断言（specs/004-smart-grouping/quickstart.md VS-401/VS-403，SC-405）：
 *   主链路：结果区「上下文丰富」区块恒在（enrichment 由 run_triage 派生，不依赖模型）；
 *     列表出现「智能聚合 · … · +2 相似」条目；展开 ALT-014 智能组 → ALT-013/ALT-015 明细 +
 *     「智能聚合（启发式）」来源标注；预埋组（4 个「重复明细」）与智能组（3 个「相似明细」）并存
 *
 * 005 追加回归断言（specs/005-feedback-loop/quickstart.md VS-501/VS-506，SC-506）：
 *   主链路：初始反馈面板空状态（「暂无反馈记录」/「暂无反馈，尚无优化建议」）；
 *     review 结果区出现反馈入口（「研判质量反馈」+ 有用/无用/误判）
 *
 * 可选 MOCK 链路（VS-03 反向）：MOCK_APP_URL 指向 mock 模式实例时，追加断言
 * 「模拟研判」标注存在（FR-010）——与 real 链路的 mock-badge-absent 互补。
 *
 * 可选 VS-05 注入链路（VS-05 场景 3 自动化）：INJECT_APP_URL 指向
 * MOCK_INJECT_INVALID=1 的 mock 实例时，追加 3 项断言——非法返回被严格校验拒绝
 * （parse 错误提示）、不渲染任何结果内容（FR-006）、出现「重试研判」入口（FR-008）。
 * 至此 VS-05 三个子场景（配置缺失/网络超时/非法注入）均有自动化覆盖：
 * 配置缺失与非法注入走浏览器 e2e，网络/超时由单测（URLError/TimeoutError 分类）覆盖。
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
 *   MOCK_APP_URL    可选 mock 模式实例地址，设置后追加「模拟研判」标注断言
 *   INJECT_APP_URL  可选「非法返回注入」实例地址（MOCK_INJECT_INVALID=1 的 mock 模式），
 *                   设置后追加 VS-05 场景 3 断言：非法返回被拒、parse 错误提示、不渲染结果、可重试
 *   CHROME_EXEC     浏览器可执行文件路径，默认从 ms-playwright 缓存自动探测
 *   TIMEOUT_MODEL   等待模型返回的上限毫秒，默认 60000
 */
const { chromium } = require("playwright");
const fs = require("fs");
const os = require("os");
const path = require("path");

const APP_URL = process.env.APP_URL || "http://127.0.0.1:8601";
const MOCK_APP_URL = process.env.MOCK_APP_URL || "";
const INJECT_APP_URL = process.env.INJECT_APP_URL || "";

// CHROME_EXEC 未显式指定时，从 ms-playwright 缓存自动探测 chrome-headless-shell
// 各版本目录（chromium_headless_shell-<ver> / chromium-<ver>），不再硬编码版本号（跨机器/升级友好）。
// 目录名用下划线分隔（chromium_headless_shell-1254）；headless shell 版优于完整版（更轻量）。
function findChromeExec() {
  if (process.env.CHROME_EXEC) return process.env.CHROME_EXEC;
  const cacheRoot =
    process.env.PLAYWRIGHT_BROWSERS_PATH ||
    path.join(os.homedir(), "Library", "Caches", "ms-playwright");
  if (!fs.existsSync(cacheRoot)) return "";
  const dirs = fs
    .readdirSync(cacheRoot)
    .filter((d) => /^chromium(_headless_shell)?-\d+$/.test(d))
    .sort();
  // 优先 headless shell 版（目录名含 _headless_shell），其次完整版（chromium-<ver>）
  for (let i = dirs.length - 1; i >= 0; i--) {
    const dir = dirs[i];
    if (dir.startsWith("chromium_headless_shell-")) {
      const candidate = path.join(cacheRoot, dir, "chrome-headless-shell-mac-arm64", "chrome-headless-shell");
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  for (let i = dirs.length - 1; i >= 0; i--) {
    const dir = dirs[i];
    if (dir.startsWith("chromium-")) {
      const candidate = path.join(cacheRoot, dir, "chrome-mac-arm64", "Chromium.app", "Contents", "MacOS", "Chromium");
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  return "";
}

const CHROME_EXEC = findChromeExec();
const TIMEOUT_MODEL = Number(process.env.TIMEOUT_MODEL || 60000);

const results = {};
const log = (name, ok, detail = "") => {
  results[name] = ok;
  console.log(`${ok ? "PASS" : "FAIL"}`, name, detail);
};

(async () => {
  if (!CHROME_EXEC) {
    console.error("未找到 chrome-headless-shell，请设置 CHROME_EXEC 或 PLAYWRIGHT_BROWSERS_PATH");
    process.exit(1);
  }
  const browser = await chromium.launch({
    executablePath: CHROME_EXEC,
    headless: true,
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 } });
  // Streamlit 是 SPA（websocket 长连接），networkidle 永不达成；domcontentloaded 后需等组件实际挂载。
  // 冷启动时首帧 DOM 可能晚于 domcontentloaded 挂载（实测约 3s 渐进渲染）——
  // 先等应用主体（统计区文本）出现，再等交互组件。
  await page.goto(APP_URL, { waitUntil: "domcontentloaded" });
  await page.getByText("告警总数", { exact: false }).first().waitFor({ timeout: 30000 });
  await page.waitForSelector('input[type="radio"]', { timeout: 20000 });
  await page.waitForTimeout(1500); // 等剩余组件（统计 metric / 聚合徽标）渲染稳定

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

  // 002 追加断言 11b：筛选「单击一次」即生效（回归防护）
  // ⚠️ 2026-12-02 曾出现「第一次点击不生效、要再点一次」：radio 传了 index=，
  // 该参数随筛选值变化会改变 widget 身份，Streamlit 当成新控件用默认值渲染。
  // 此类问题 AppTest 抓不到（它直接写控件值），只有真实点击能暴露，故在此加断言。
  const queueRows = () =>
    page.locator('[data-testid="stRadioGroup"][aria-orientation="vertical"] label').count();
  const seg = (t) =>
    page.locator(`[data-testid="stRadioGroup"][aria-orientation="horizontal"] label:has-text("${t}")`);

  const allRows = await queueRows();
  await seg("HIGH").click();
  await page.waitForTimeout(1500);
  const highRows = await queueRows();
  log(
    "filter applies on first click",
    highRows > 0 && highRows !== allRows,
    `全部=${allRows} 条，单击 HIGH 后=${highRows} 条（应一次性变化）`
  );

  await seg("LOW").click();
  await page.waitForTimeout(1500);
  const lowRows = await queueRows();
  log(
    "filter switches on first click",
    lowRows > 0 && lowRows !== highRows,
    `HIGH=${highRows} 条，单击 LOW 后=${lowRows} 条（连续切换也应一次生效）`
  );

  await seg("全部").click();
  await page.waitForTimeout(1500);
  log(
    "filter reset to all",
    (await queueRows()) === allRows,
    `恢复「全部」后应回到 ${allRows} 条`
  );

  const radios = await page.locator('input[type="radio"]').count();
  log("alert list >=5", radios >= 5, `radio count=${radios}`);

  // 005 追加断言：反馈面板空状态（未研判时应显示空状态而非报错，FR-507）
  // 注：「暂无反馈记录」在折叠的 expander 内（innerText 不可见），故断言 expander 标题 + 建议空状态文本
  log(
    "feedback panel empty states",
    body.includes("反馈记录（0 条）") && body.includes("暂无反馈，尚无优化建议"),
    "反馈记录/优化建议面板应显示空状态"
  );

  await page.locator('label:has-text("ALT-003")').click();
  await page.waitForTimeout(1200);
  const detail = await page.innerText("body");
  log("detail shows ALT-003", detail.includes("ALT-003") && detail.includes("SSH"));

  // 点击研判 → 应立即出现加载态（FR-004，Streamlit st.spinner 遮罩，含「研判中」文本）
  await page.locator('button:has-text("开始 AI 研判")').click();
  let sawAnalyzing = false;
  try {
    await page.getByText("研判中").first().waitFor({ timeout: 5000 });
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
  // 003 追加断言：结果区 ATT&CK 映射分区恒在（有映射渲染卡片 / 无映射渲染占位，FR-306/307）。
  // 只断言分区标题（静态可见），不断言具体技术 ID——真实模型输出值不稳定（spec 003 e2e 约束）。
  log(
    "attack map section rendered",
    body2.includes("ATT&CK 技术映射"),
    "结果区应渲染 ATT&CK 技术映射分区"
  );
  // 004 追加断言：上下文丰富区块恒在（enrichment 由 run_triage 派生，不依赖模型输出）
  log(
    "enrichment section rendered",
    body2.includes("上下文丰富"),
    "结果区应渲染上下文丰富区块（资产/历史行为/威胁情报）"
  );
  // 005 追加断言：结果区反馈入口（review 状态，FR-501 / R-505）
  log(
    "feedback entry visible",
    body2.includes("研判质量反馈") && body2.includes("有用") && body2.includes("误判"),
    "review 结果区应出现反馈入口（有用/无用/误判）"
  );
  log("mock badge absent", !body2.includes("模拟研判"), "real 模式不应有模拟研判标注");

  await page.locator('button:has-text("✅ 确认研判")').click();
  await page.waitForTimeout(1000);
  const body3 = await page.innerText("body");
  log("confirmed", body3.includes("已确认"));
  log("list state confirmed", body3.includes("状态 已确认"));

  // 002 聚合展开/明细/查看/折叠（FR-109/110，VS-105 场景 2/3）——纯静态交互，不依赖模型输出。
  // 注：此前点开过 ALT-003 详情（step 4）与研判确认，聚合组结构不变；展开态初始为空。
  // 展开 ALT-003 组（+2 重复：ALT-028/ALT-029）
  await page.locator('button:has-text("🔽 展开 ALT-003 重复明细")').click();
  await page.waitForTimeout(1200);
  const expandedBody = await page.innerText("body");
  log(
    "group expand shows duplicates",
    expandedBody.includes("ALT-028") && expandedBody.includes("ALT-029"),
    "展开后应显示组内重复告警 ALT-028/ALT-029 明细"
  );
  log(
    "group expand shows collapse button",
    expandedBody.includes("🔼 折叠 ALT-003"),
    "展开后应出现折叠按钮"
  );
  // 点击组内明细「查看」→ 详情区切换为该重复告警（FR-110，只切 current_alert_id）
  await page.locator('button:has-text("查看")').first().click();
  await page.waitForTimeout(1200);
  const viewBody = await page.innerText("body");
  // 详情区标题「告警详情」下方出现该重复告警的 ID（ALT-028 或 ALT-029）
  log(
    "group detail view switches alert",
    viewBody.includes("ALT-028") || viewBody.includes("ALT-029"),
    "点击明细「查看」后详情区应切换为组内重复告警"
  );
  // 零状态迁移：详情切换不触发研判，未出现加载态；返回列表区仍可见聚合条目
  log(
    "group view no state transition",
    !viewBody.includes("研判中"),
    "点击明细查看不应触发研判（MUST NOT 调 transition）"
  );
  // 折叠 ALT-003 组 → 明细消失，详情区保持（不因折叠丢失当前告警）
  await page.locator('button:has-text("🔼 折叠 ALT-003")').click();
  await page.waitForTimeout(1200);
  const collapsedBody = await page.innerText("body");
  log(
    "group collapse hides duplicates",
    !collapsedBody.includes("ALT-029") && collapsedBody.includes("🔽 展开 ALT-003"),
    "折叠后组内明细应消失并恢复展开按钮"
  );
  // 折叠后详情区仍为刚才查看的重复告警（ALT-028/029），未被重置
  log(
    "group collapse keeps detail",
    collapsedBody.includes("ALT-028") || collapsedBody.includes("ALT-029"),
    "折叠后详情区应保持当前查看的告警"
  );

  // 004 智能聚合（FR-401/404，VS-401）：静态可见元素断言，不依赖模型输出。
  // 列表出现智能组条目（203.0.113.4 + port_scan 3 条 → master ALT-014）
  const smartListBody = await page.innerText("body");
  log(
    "smart group entry present",
    smartListBody.includes("智能聚合") && smartListBody.includes("+2 相似"),
    "列表应出现「智能聚合 · … · +2 相似」条目"
  );
  // 展开智能组 → 明细含 ALT-013/ALT-015 + 来源标注「智能聚合（启发式）」
  await page.locator('button:has-text("🔽 展开 ALT-014 相似明细")').click();
  await page.waitForTimeout(1000);
  const smartExpandedBody = await page.innerText("body");
  log(
    "smart group expand shows similar",
    smartExpandedBody.includes("ALT-013") && smartExpandedBody.includes("ALT-015"),
    "智能组展开后应显示相似告警 ALT-013/ALT-015"
  );
  log(
    "smart group source label",
    smartExpandedBody.includes("智能聚合（启发式）"),
    "智能组明细应标注来源「智能聚合（启发式）」，与预埋组「重复告警」区分"
  );
  // 与预埋组并存：预埋组展开按钮同时存在（4 个「重复明细」+ 3 个「相似明细」）
  const expandRepeats = await page.locator('button:has-text("重复明细")').count();
  const expandSimilar = await page.locator('button:has-text("相似明细")').count();
  log(
    "prebuilt and smart groups coexist",
    expandRepeats === 4 && expandSimilar === 3,
    `预埋组=${expandRepeats} 智能组=${expandSimilar}（应 4 + 3）`
  );

  // 可选 MOCK 链路（VS-03 反向）：MOCK_APP_URL 指向 mock 实例时，断言「模拟研判」标注存在（FR-010）
  // + 003 映射固定值（VS-302）：mock 按场景固定生成映射，ID 断言稳定可靠。
  if (MOCK_APP_URL) {
    const mockPage = await browser.newPage({ viewport: { width: 1440, height: 960 } });
    await mockPage.goto(MOCK_APP_URL, { waitUntil: "domcontentloaded" });
    await mockPage.getByText("告警总数").first().waitFor({ timeout: 20000 });
    await mockPage.waitForSelector('input[type="radio"]', { timeout: 20000 });
    await mockPage.waitForTimeout(1500);
    const mockBody = await mockPage.innerText("body");
    log("mock badge present", mockBody.includes("模拟研判"), "mock 模式应显示「模拟研判」标注");

    // 003 VS-302 场景 2：ssh 告警 → 映射卡片含 T1110 / T1110.001 / Credential Access
    await mockPage.locator('label:has-text("ALT-003")').click();
    await mockPage.waitForTimeout(800);
    await mockPage.locator('button:has-text("开始 AI 研判")').click();
    await mockPage.waitForSelector('button:has-text("✅ 确认研判")', { timeout: 15000 });
    const mockSshBody = await mockPage.innerText("body");
    log(
      "mock attack mapping ssh",
      mockSshBody.includes("T1110") && mockSshBody.includes("T1110.001") && mockSshBody.includes("Credential Access"),
      "mock ssh 场景应显示 T1110 / T1110.001 / Credential Access"
    );

    // 003 VS-301 场景 4：良性场景 → 专用占位说明（不渲染空卡片）
    await mockPage.locator('label:has-text("ALT-017")').click();
    await mockPage.waitForTimeout(800);
    await mockPage.locator('button:has-text("开始 AI 研判")').click();
    await mockPage.waitForSelector('button:has-text("✅ 确认研判")', { timeout: 15000 });
    const mockBenignBody = await mockPage.innerText("body");
    log(
      "mock benign placeholder",
      mockBenignBody.includes("良性行为，不映射攻击技术"),
      "良性场景应显示「良性行为，不映射攻击技术」占位说明"
    );
    await mockPage.close();
  }

  // 可选 VS-05 场景 3 注入链路：INJECT_APP_URL 指向 MOCK_INJECT_INVALID=1 的 mock 实例。
  // 注入非法 TriageResult → run_triage 严格校验拒绝（AIValidationError, kind=parse）→
  // 界面应显示 parse 类错误提示、不渲染任何结果分区、出现「重试研判」入口（FR-006/FR-008）。
  if (INJECT_APP_URL) {
    const injectPage = await browser.newPage({ viewport: { width: 1440, height: 960 } });
    await injectPage.goto(INJECT_APP_URL, { waitUntil: "domcontentloaded" });
    await injectPage.waitForSelector('input[type="radio"]', { timeout: 20000 });
    await injectPage.waitForTimeout(1500);
    // 选中一条普通告警，触发研判（注入实例无真实模型，返回极快）
    await injectPage.locator('label:has-text("ALT-003")').click();
    await injectPage.waitForTimeout(800);
    await injectPage.locator('button:has-text("开始 AI 研判")').click();
    // 校验失败立即落 review→failed，错误提示与重试按钮出现
    await injectPage.waitForSelector('button:has-text("重试研判")', { timeout: 10000 });
    const injectBody = await injectPage.innerText("body");
    // parse 错误提示（FR-008 分类提示；页面用 kind != config/network 分支渲染「无法解析或不符合格式」）
    log(
      "inject parse error shown",
      injectBody.includes("无法解析或不符合格式") || injectBody.includes("不符合格式"),
      "非法返回应提示解析/格式错误"
    );
    // 不渲染结果分区（FR-006：未校验内容绝不渲染）
    log(
      "inject result not rendered",
      !injectBody.includes("行为定性") && !injectBody.includes("研判结果"),
      "非法返回不应渲染任何结果内容"
    );
    // 重试入口存在（FR-008：失败可感知与重试）
    log(
      "inject retry available",
      injectBody.includes("重试研判"),
      "失败后应出现重试研判入口"
    );
    await injectPage.close();
  }

  await page.screenshot({ path: "/tmp/e2e_ok.png", fullPage: true });
  await browser.close();
  console.log("\n=== SUMMARY ===");
  for (const [k, v] of Object.entries(results)) console.log(v ? "✓" : "✗", k);
  process.exit(Object.values(results).every(Boolean) ? 0 : 1);
})();
