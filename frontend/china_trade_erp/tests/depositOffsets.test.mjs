import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import * as Vue from 'vue'

const source=await readFile(new URL('../src/components/DepositOffsets.vue',import.meta.url),'utf8')
const script=source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm,'')
function fixture(api,accept=true) {
  let identity=0
  return new Function('Vue','axios','defineProps','defineEmits','defineExpose','txt','askAction','crypto', 'const {computed,ref,watch}=Vue;'+script+';return {balances,entries,currency,amount,comment,eligible,maximum,reversing,submit,reverse,canClose,error};')(
    Vue,api,()=>({counterpartyId:3}),()=>()=>{},()=>{},ru=>ru,()=>accept,{randomUUID:()=>`request-${++identity}`})
}
test('offset shows only currencies available in both deposits and uses the smaller balance',()=>{
  const env=fixture({})
  env.balances.value=[{currency_code:'RUB',supplier:'100',customer:'60'},{currency_code:'CNY',supplier:'900',customer:'0'}]
  env.currency.value='RUB'
  assert.equal(env.eligible.value.length,1)
  assert.equal(env.maximum.value,60)
})
test('declining the review does not submit a deposit offset',async()=>{
  const env=fixture({post:()=>assert.fail('No mutation without review')},false)
  env.currency.value='RUB';env.amount.value='20';env.comment.value='Agreement'
  await env.submit()
  assert.equal(env.amount.value,'20')
})
test('an uncertain request retries with the same idempotency key',async()=>{
  const requests=[]
  const env=fixture({post:async(url,body)=>{requests.push({url,body});throw new Error('offline')}})
  env.currency.value='RUB';env.amount.value='20';env.comment.value='Agreement'
  await env.submit();await env.submit()
  assert.equal(requests[0].body.request_id,requests[1].body.request_id)
  assert.equal(requests[0].body.currency_code,'RUB')
  assert.equal(requests[0].url,'/api/counterparties/3/deposit-offsets/')
})
test('a pending offset blocks closing until cleared or submitted',()=>{
  const env=fixture({})
  assert.equal(env.canClose(),true)
  env.amount.value='20'
  assert.equal(env.canClose(),false)
  env.amount.value='';env.comment.value=''
  assert.equal(env.canClose(),true)
})
