import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { computed, ref } from 'vue';

const source = await readFile(new URL('../src/components/PersonalNotebook.vue',import.meta.url),'utf8');
const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*;\s*$/gm,'');
function notebook(api, confirmDelete = async () => false) {
  return new Function('computed','ref','watch','onBeforeUnmount','axios','accessState','t','window','confirmDelete',
    script+'\nreturn {drafts,edits,edit,save,remove,busy,error,openKind,activeKind,isOpen,menuOpen};')(computed,ref,()=>{},()=>{},api,{user:{id:1,company_id:2}},value=>value,new EventTarget(),confirmDelete);
}

test('cancelled confirmation sends no delete request; approval deletes exactly once',async()=>{
  let calls = 0, approve = false;
  const state = notebook({delete:async()=>{calls++;},get:async()=>({data:[]})}, async()=>approve);
  await state.remove({id:7,kind:'note'});
  assert.equal(calls,0);
  approve = true;
  await state.remove({id:7,kind:'note'});
  assert.equal(calls,1);
});

test('saving an inline note preserves the independent reusable-text draft and sends its reminder',async()=>{
  let payload;
  const state=notebook({post:async(url,data)=>{payload=data;},get:async()=>({data:[]})});
  state.drafts.value.note.body='Call the supplier';
  state.drafts.value.note.reminderEnabled=true;
  state.drafts.value.note.reminderLocal='2027-01-15T12:30';
  state.drafts.value.snippet.body='  Account details\n';
  await state.save('note');
  assert.equal(payload.kind,'note');
  assert.equal(payload.body,'Call the supplier');
  assert.equal(payload.remind_at,new Date('2027-01-15T12:30').toISOString());
  assert.equal(state.drafts.value.note.body,'');
  assert.equal(state.drafts.value.snippet.body,'  Account details\n');
  assert.equal(state.busy.value,false);
});

test('a failed save leaves text and reminder settings available for retry',async()=>{
  const state=notebook({post:async()=>{throw {response:{data:{detail:'Temporary error'}}};}});
  state.drafts.value.snippet.body='Reusable text';
  await state.save('snippet');
  assert.equal(state.drafts.value.snippet.body,'Reusable text');
  assert.equal(state.error.value,'Temporary error');
  assert.equal(state.busy.value,false);
});

test('editing an existing card patches that note and preserves new-note drafts',async()=>{
  let patch;
  const state=notebook({patch:async(url,payload)=>{patch={url,payload};},get:async()=>({data:[]})});
  state.drafts.value.note.body='Unfinished new note';
  state.drafts.value.snippet.body='Unfinished reusable text';
  await state.edit({id:23,kind:'note',title:'',body:'Original',is_done:false,remind_at:null});
  assert.equal(state.edits.value.note.id,23);
  assert.equal(state.drafts.value.note.body,'Unfinished new note');
  state.edits.value.note.body='Edited in place';
  await state.save('note',true);
  assert.equal(patch.url,'/api/personal-notes/23/');
  assert.equal(patch.payload.body,'Edited in place');
  assert.equal(state.edits.value.note,null);
  assert.equal(state.drafts.value.note.body,'Unfinished new note');
  assert.equal(state.drafts.value.snippet.body,'Unfinished reusable text');
});

test('choosing a notebook section opens only that section and closes its menu',()=>{
  const state=notebook({get:async()=>({data:[]})});
  state.menuOpen.value=true;
  state.openKind('snippet');
  assert.equal(state.activeKind.value,'snippet');
  assert.equal(state.isOpen.value,true);
  assert.equal(state.menuOpen.value,false);
  state.openKind('note');
  assert.equal(state.activeKind.value,'note');
});
