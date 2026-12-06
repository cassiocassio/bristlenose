// Where Playwright is: $PLAYWRIGHT_MODULE, else this checkout's e2e/node_modules.
// A worktree has no e2e/node_modules of its own: point PLAYWRIGHT_MODULE at the
// main checkout's (…/e2e/node_modules/playwright).
const path = require('path');
const where = process.env.PLAYWRIGHT_MODULE || path.join(__dirname, '..', '..', 'e2e', 'node_modules', 'playwright');
module.exports = require(where);
// The lab page, unless a path is given as the first argument.
module.exports.labPath = path.resolve(process.argv[2] || path.join(__dirname, '..', '..', 'docs', 'mockups', 'notebook-grip-lab.html'));
// Where screenshots go, unless a folder is given as the second argument.
module.exports.outDir = process.argv[3] || require('os').tmpdir();
