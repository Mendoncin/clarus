import { u } from './public-id-fixtures.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { createState, mergeMessages } from '../../apps/widget/static/widget/js/state.js';

test('pending identity stays separate from persisted Message IDs and sources',()=>{
  const state=createState();assert.equal(state.pending,null);
  state.pending={id:'pending-1',role:'user',content:'Q',sources:[]};
  const first={id:u(1),role:'user',content:'Q',sources:[]};
  const answer={id:u(2),role:'assistant',content:'Answer',sources:[{document_name:'Manual'}]};
  const persisted=mergeMessages([first,answer],state.pending,[answer]);
  assert.deepEqual(persisted,[first,answer]);assert.equal(persisted[1].sources[0].document_name,'Manual');
});
