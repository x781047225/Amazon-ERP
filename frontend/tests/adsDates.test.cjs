const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),ts=require('typescript');
const mod={exports:{}};
vm.runInNewContext(ts.transpileModule(fs.readFileSync(require('node:path').resolve(__dirname,'../src/adsDates.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,{module:mod,exports:mod.exports,Intl,Date});
const dates=(kind,at,zones)=>Array.from(mod.exports.adsPeriodDates(kind,new Date(at),zones));
// Beijing has crossed midnight; UK and Germany have not finished December 4.
for(const zone of ['Europe/London','Europe/Berlin'])assert.deepEqual(dates('7','2026-12-04T17:00:00Z',zone),['2026-11-27','2026-12-03']);
assert.deepEqual(dates('today','2026-12-04T17:00:00Z','Europe/London'),['2026-12-04','2026-12-04']);
assert.deepEqual(dates('yesterday','2026-12-04T17:00:00Z','Europe/London'),['2026-12-03','2026-12-03']);
assert.deepEqual(dates('7','2026-12-04T23:30:00Z','Europe/Berlin'),['2026-11-28','2026-12-04']);
assert.deepEqual(dates('7','2026-12-04T23:30:00Z',['Europe/London','Europe/Berlin']),['2026-11-27','2026-12-03']);
assert.deepEqual(dates('7','2026-06-04T23:30:00Z','Europe/London'),['2026-05-29','2026-06-04']);
assert.deepEqual(dates('7','2026-03-29T23:30:00Z','Europe/London'),['2026-03-23','2026-03-29']);
assert.deepEqual(dates('7','2026-10-25T23:30:00Z','Europe/London'),['2026-10-18','2026-10-24']);
assert.deepEqual(dates('3','2026-12-05T01:00:00Z','America/Los_Angeles'),['2026-12-01','2026-12-03']);
assert.deepEqual(dates('m3','2026-06-01T12:00:00Z','Europe/London'),['2026-03-01','2026-05-31']);
console.log('PASS: UK/DE local midnight, mixed account zones, summer/winter DST, US day and month boundaries');
