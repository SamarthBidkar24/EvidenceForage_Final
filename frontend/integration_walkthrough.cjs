const { chromium } = require('playwright');

const base = 'http://127.0.0.1:5173';
const question = 'How do retrieval-augmented generation systems use adaptive or iterative retrieval to answer multi-hop questions, and what limitations do the studies report?';
const logs = [];
const log = (...parts) => { const line = parts.join(' '); logs.push(line); console.log(line); };

(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe' });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1050 } });
  page.setDefaultTimeout(20_000);
  const pageErrors = [];
  page.on('pageerror', e => pageErrors.push(e.message));
  page.on('console', m => { if (m.type() === 'error') pageErrors.push(m.text()); });
  try {
    await page.goto(base, { waitUntil: 'networkidle', timeout: 30_000 });
    await page.screenshot({ path: 'integration-dashboard.png', fullPage: true });
    await page.getByRole('heading', { name: 'Good research starts with evidence.' }).waitFor();
    log('dashboard loaded');
    await page.getByRole('link', { name: 'New Research' }).first().click();
    await page.getByPlaceholder('What do you want to investigate?').fill(question);
    await page.getByPlaceholder('A concise name for this research session').fill('Adaptive retrieval for multi-hop RAG');
    await page.getByPlaceholder('What should the research help you understand?').fill('Compare adaptive and iterative retrieval approaches for multi-hop question answering.');
    await page.getByPlaceholder('Topics, boundaries or exclusions').fill('Research abstracts on RAG retrieval strategies and multi-hop evaluation; exclude unrelated legal or domain-specific deployments.');
    await page.getByPlaceholder('Name shown in session history').fill('Integration Researcher');
    await page.getByRole('button', { name: /Create session & generate plan/ }).click();
    await page.waitForURL(/\/research\/[0-9a-f-]+\/plan$/, { timeout: 150_000 });
    const sessionId = page.url().match(/\/research\/([0-9a-f-]+)\/plan$/)[1];
    log('created session', sessionId);
    if (await page.getByRole('button', { name: 'Retry plan generation' }).count()) throw new Error('Plan generation failed; inspect the visible error before proceeding.');
    await page.getByRole('button', { name: 'Save changes' }).waitFor();
    const planAreas = page.locator('textarea');
    const oldQuery = await planAreas.nth(1).inputValue();
    await planAreas.nth(1).fill(`${oldQuery} adaptive retrieval and multi-hop query evaluation`);
    await page.getByRole('button', { name: 'Save changes' }).click();
    await page.getByRole('button', { name: 'Approve plan' }).click();
    await page.getByRole('link', { name: 'Continue to source review' }).click();
    await page.getByRole('button', { name: 'Retrieve sources' }).click({ timeout: 100_000 });
    await page.getByText('Original abstract').first().waitFor({ timeout: 100_000 });
    const titles = await page.locator('section.card').filter({ has: page.getByText('Original abstract') }).evaluateAll(cards => cards.map(c => ({ title: c.querySelector('h3')?.innerText || '', text: c.innerText })));
    log('retrieved source cards', String(titles.length));
    titles.forEach((x, i) => log(`source[${i}]`, x.title, '|', x.text.replace(/\s+/g, ' ').slice(0, 500)));
    const useful = /RAG|retriev|multi.?hop|question answering|adaptive|iterative/i;
    let acceptedSources = 0;
    for (const source of titles) {
      const card = page.locator('section.card').filter({ has: page.getByText('Original abstract') }).filter({ hasText: source.title }).first();
      if (useful.test(source.title + ' ' + source.text.slice(0, 1000))) {
        await card.getByRole('button', { name: 'Accept', exact: true }).click();
        acceptedSources++;
      } else {
        await card.getByRole('button', { name: 'Reject', exact: true }).click();
        await card.getByPlaceholder('Reason for rejecting this source').fill('Outside the selected scope of adaptive or multi-hop RAG retrieval.');
        await card.getByRole('button', { name: 'Save rejection' }).click();
      }
    }
    if (acceptedSources < 2) throw new Error(`Only ${acceptedSources} in-scope sources were found; inspect titles and retrieve additional task sources.`);
    await page.getByRole('button', { name: 'Approve source collection' }).click();
    await page.getByRole('button', { name: 'Start evidence extraction' }).click({ timeout: 260_000 });
    log('source review approved; evidence run request returned');
    await page.getByRole('link', { name: 'Continue to evidence review' }).click();
    await page.getByRole('button', { name: 'Extracted evidence' }).waitFor({ timeout: 30_000 }).catch(() => {});
    const evidenceRes = await page.request.get(`${base}/api/research/${sessionId}/evidence`);
    if (!evidenceRes.ok()) throw new Error(`Evidence read failed: ${evidenceRes.status()} ${await evidenceRes.text()}`);
    const evidenceData = await evidenceRes.json();
    log('evidence count', String(evidenceData.evidence.length), 'coverage', JSON.stringify(evidenceData.task_coverage));
    for (const item of evidenceData.evidence) log('claim', item.evidence_id, item.validation_status, item.claim, '| quote:', item.supporting_quotation, '| source:', item.source_details?.[0]?.title);
    const unsupported = evidenceData.evidence.filter(x => x.validation_status === 'unsupported');
    for (const item of evidenceData.evidence) {
      const card = page.locator('article').filter({ hasText: item.claim }).first();
      if (item.validation_status === 'unsupported') {
        await card.getByRole('button', { name: 'Reject', exact: true }).click();
        await card.getByPlaceholder('Reason for rejecting this evidence').fill('Unsupported by the source quotation or not relevant to the assigned research task.');
        await card.getByRole('button', { name: 'Save reason' }).click();
      } else {
        if (item.support_references?.some(x => x.source_decision === 'low_confidence')) {
          await card.getByRole('checkbox', { name: /explicitly confirm the low-confidence support/i }).check();
        }
        await card.getByRole('button', { name: 'Accept', exact: true }).click();
      }
    }
    const comparisonButton = page.getByRole('button', { name: /comparisons/i });
    if (await comparisonButton.count()) await comparisonButton.click();
    const comparisons = evidenceData.comparisons.flatMap(g => g.comparisons || []);
    for (const comparison of comparisons) {
      if (comparison.review_decision !== 'pending') continue;
      const card = page.locator('div.rounded-xl.border.p-4').filter({ hasText: comparison.explanation }).first();
      const retain = comparison.classification === 'direct_contradiction' ? 'Retain both positions' : 'Retain comparison';
      await card.getByRole('button', { name: retain }).click();
    }
    await page.getByRole('button', { name: 'Approve evidence for reporting' }).click();
    log('evidence review approved; unsupported rejected', String(unsupported.length));
    await page.getByRole('link', { name: 'Set report instructions' }).click();
    await page.getByLabel('Report title').fill('Adaptive Retrieval for Multi-Hop RAG');
    await page.getByLabel('Intended audience').fill('Research engineers and technical leads');
    await page.getByLabel('Preferred format').selectOption({ label: 'Technical report' });
    await page.getByLabel('Required depth').selectOption({ label: 'Standard' });
    await page.getByLabel(/Focus areas/).fill('adaptive retrieval, multi-hop evaluation, study limitations');
    await page.getByLabel('Additional presentation instructions').fill('Keep each finding scoped to its cited study and preserve evaluation conditions.');
    await page.getByRole('button', { name: 'Generate draft' }).click({ timeout: 150_000 });
    await page.getByRole('heading', { name: 'Review research report' }).waitFor({ timeout: 30_000 });
    const draftRes = await page.request.get(`${base}/api/research/${sessionId}/report/draft`);
    if (!draftRes.ok()) throw new Error(`Draft read failed: ${draftRes.status()}`);
    const draft = (await draftRes.json()).draft;
    await page.screenshot({ path: 'integration-draft.png', fullPage: true });
    const statements = [...draft.executive_summary, ...draft.key_findings.flatMap(t => t.findings), ...draft.conclusions, ...draft.limitations];
    const grounding = [];
    for (const statement of statements.slice(0, 3)) {
      const id = statement.evidence_ids?.[0];
      const item = evidenceData.evidence.find(x => x.evidence_id === id);
      grounding.push({ text: statement.text, evidenceId: id, claim: item?.claim, quote: item?.supporting_quotation, title: item?.source_details?.[0]?.title, citations: statement.citations });
    }
    log('draft section count', String(draft.section_count), 'citation count', String(draft.references.length), 'integrity', JSON.stringify(draft.citation_integrity));
    log('grounding sample', JSON.stringify(grounding));
    log('coverage gap disclosures', JSON.stringify(draft.key_findings.filter(t => t.coverage_gap).map(t => ({ task: t.research_task_id, disclosure: t.gap_disclosure }))));
    const fs = require('fs');
    fs.writeFileSync('integration-walkthrough-state.json', JSON.stringify({ sessionId, acceptedSources, evidenceCount: evidenceData.evidence.length, unsupported: unsupported.length, comparisons: comparisons.length, draft, grounding, pageErrors }, null, 2));
    log('PAUSED BEFORE FINAL APPROVAL; persisted report draft is ready for manual grounding inspection');
  } catch (e) {
    console.error('WALKTHROUGH_ERROR', e.stack || e);
    try { await page.screenshot({ path: 'integration-error.png', fullPage: true }); } catch {}
    process.exitCode = 1;
  } finally {
    await page.context().close();
    await browser.close();
    log('page errors', JSON.stringify(pageErrors));
  }
})();
