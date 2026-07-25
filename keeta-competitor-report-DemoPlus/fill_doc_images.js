// Fill thumbnail images into the Feishu document demo cells
// Reads the markdown report to extract file_tokens, then uses lark-cli to update doc cells
const { execSync } = require('child_process');
const fs = require('fs');

const DOC_ID = 'TaR1d9lIQoV2z3xginqcoxY1nmd';
const MD_PATH = 'output/报告_2026-04-28_2026-05-04.md';

// Step 1: Extract file_tokens from markdown in order
const mdContent = fs.readFileSync(MD_PATH, 'utf-8');
const tokenRegex = /\[缩略图\]\(file_token:([A-Za-z0-9]+)\)/g;
const tokens = [];
let match;
while ((match = tokenRegex.exec(mdContent)) !== null) {
    tokens.push(match[1]);
}
console.log(`Found ${tokens.length} file_token references in markdown`);

// Step 2: Fetch document XML with IDs to find all demo cells containing "缩略图"
const fetchResult = execSync(
    `lark-cli docs +fetch --doc ${DOC_ID} --scope keyword --keyword "缩略图" --detail with-ids --format json`,
    { encoding: 'utf-8', timeout: 30000 }
);
const fetchData = JSON.parse(fetchResult);
const xml = fetchData.data.document.content;

// Extract paragraph IDs that contain just "缩略图" text (these are the demo cells)
// Pattern: <p id="XXX">缩略图</p>
const cellRegex = /<p id="([^"]+)">缩略图<\/p>/g;
const cellIds = [];
while ((match = cellRegex.exec(xml)) !== null) {
    cellIds.push(match[1]);
}
console.log(`Found ${cellIds.length} demo cell paragraph IDs in document`);

// Step 3: Match tokens to cell IDs (same order)
const pairs = [];
for (let i = 0; i < Math.min(tokens.length, cellIds.length); i++) {
    pairs.push({ blockId: cellIds[i], token: tokens[i] });
}
console.log(`Will update ${pairs.length} cells with images`);

// Step 4: Replace each cell with an image
let success = 0, failed = 0;
for (const { blockId, token } of pairs) {
    const newContent = `<p><img src="${token}" width="120" height="120"/></p>`;
    try {
        const cmd = `lark-cli docs +update --doc ${DOC_ID} --command block_replace --block-id ${blockId} --content "${newContent.replace(/"/g, '\\"')}"`;
        execSync(cmd, { encoding: 'utf-8', timeout: 15000 });
        success++;
        if (success % 5 === 0) console.log(`  Progress: ${success}/${pairs.length}`);
    } catch (e) {
        failed++;
        console.error(`  Failed block ${blockId}: ${e.message.substring(0, 100)}`);
    }
}

console.log(`\nDone! Success: ${success}, Failed: ${failed}`);
console.log(`Document URL: https://bluefocus.feishu.cn/docx/${DOC_ID}`);
