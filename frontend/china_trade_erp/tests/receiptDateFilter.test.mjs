import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {parse as parseSfc} from '@vue/compiler-sfc';
import {parse} from '@babel/parser';

for(const [page,param] of [['SupplierOrdersPage','planned_receipt_date'],['CustomerOrdersPage','supplier_receipt_date']]) {
  const source=await readFile(new URL(`../src/views/${page}.vue`,import.meta.url),'utf8');
  const script=parseSfc(source).descriptor.script.content;
  const component=parse(script,{sourceType:'module'}).program.body.find(node=>node.type==='ExportDefaultDeclaration').declaration;
  function method(group,name,bindings={}){
    const properties=group ? component.properties.find(property=>property.key.name===group).value.properties : component.properties;
    const node=properties.find(property=>(property.key.name || property.key.value)===name);
    return new Function('window',...Object.keys(bindings),`return function(${node.params.map(param=>script.slice(param.start,param.end)).join(",")}) ${script.slice(node.body.start,node.body.end)}`)({clearTimeout(){}},...Object.values(bindings));
  }
  test(`${page}: notification date clears unrelated filters and is sent to the server`,()=>{
    const context={$route:{query:{[param]:'2026-12-01'}},filters:{status:9,prepaidBalance:true,customerQuery:'Old search'},saveTableState(){},searchQuery:'Old',page:4,pageSize:30,isSamples:false};
    context.receiptDateFilter=method('computed','receiptDateFilter').call(context);
    method('methods','prepareReceiptFilter').call(context);
    const query=method('methods','orderQueryParams').call(context);
    if(page==='SupplierOrdersPage'){assert.equal(query.planned_receipt_from,'2026-12-01');assert.equal(query.planned_receipt_to,'2026-12-01');}
    else assert.equal(query[param],'2026-12-01');
    assert.equal(query.page,1);
    assert.equal(query.search,undefined);
    assert.equal(query.status,undefined);
    assert.equal(query.prepaid_balance,undefined);
  });
  test(`${page}: clearing the date preserves unrelated URL parameters and query changes refresh an already open list`,()=>{
    let replaced,loaded=0;
    const context={$route:{query:{[param]:'2026-12-01',other:'keep'}},$router:{replace:next=>{replaced=next;}},fetchOrders:()=>loaded++};
    if(page==='SupplierOrdersPage'){context.filters={receiptFrom:'2026-12-01',receiptTo:'2026-12-01'};context.receiptRangeChanged=()=>method('methods','removeReceiptQuery').call(context);}
    method('methods','clearReceiptFilter').call(context);
    assert.deepEqual(replaced,{query:{other:'keep'}});
    context.prepareReceiptFilter=()=>{};
    method('watch',page==='SupplierOrdersPage'?'$route.query.planned_receipt_date':'receiptDateFilter').call(context,'2026-12-02');
    assert.equal(loaded,1);
  });
  test(`${page}: clicking the same receipt notification resets extra filters on an already open date`,()=>{
    let prepared=0,loaded=0;
    const path=page==='SupplierOrdersPage'?'/supplier-orders':'/customer-orders';
    const context={$route:{path},receiptDateFilter:'2026-12-01',prepareReceiptFilter:()=>prepared++,fetchOrders:()=>loaded++};
    method('methods','handleReceiptNotification').call(context,{detail:{path,query:{[param]:'2026-12-01'}}});
    assert.equal(prepared,1); assert.equal(loaded,1);
    method('methods','handleReceiptNotification').call(context,{detail:{path,query:{[param]:'2026-12-02'}}});
    assert.equal(loaded,1,'A different date is handled by route navigation');
  });

  if(page==='SupplierOrdersPage') {
    test('returning from a detail keeps a saved receipt range and page even when the notification URL is still present',()=>{
      let prepared=0,loaded=0;
      const context={receiptDateFilter:'2026-12-01',filters:{receiptFrom:'2026-12-01',receiptTo:'2026-12-01'},page:3,
        restoreTableState(){},prepareReceiptFilter:()=>prepared++,fetchAux(){},fetchOrders:()=>loaded++};
      method(null,'created').call(context);
      assert.equal(prepared,0);
      assert.equal(context.page,3);
      assert.equal(loaded,1);
    });
    test('saved table state restores both date boundaries and pagination after opening an order',()=>{
      let saved,pushed;
      const context={tableStateKey:'supplier-orders',sectionPath:'/supplier-orders',page:3,searchQuery:'factory',filters:{receiptFrom:'2026-12-01',receiptTo:'2026-12-10',status:4},$router:{push:path=>pushed=path}};
      context.saveTableState=()=>method('methods','saveTableState',{saveTableStateSnapshot:(key,value)=>{saved=JSON.parse(JSON.stringify(value));}}).call(context);
      method('methods','editOrder').call(context,{id:27});
      assert.equal(pushed,'/supplier-orders/27');
      const restored={tableStateKey:'supplier-orders'};
      method('methods','restoreTableState',{restoreTableStateSnapshot:()=>saved}).call(restored);
      assert.equal(restored.filters.receiptFrom,'2026-12-01');
      assert.equal(restored.filters.receiptTo,'2026-12-10');
      assert.equal(restored.page,3);assert.equal(restored.searchQuery,'factory');assert.equal(restored.filters.status,4);
    });
    test('manual ranges support either boundary and detect reversed dates',()=>{
      const context={filters:{receiptFrom:'2026-12-01',receiptTo:'2026-12-10'},page:1};
      let query=method('methods','orderQueryParams').call(context);
      assert.equal(query.planned_receipt_from,'2026-12-01');assert.equal(query.planned_receipt_to,'2026-12-10');
      context.filters.receiptFrom='';query=method('methods','orderQueryParams').call(context);
      assert.equal(query.planned_receipt_from,undefined);assert.equal(query.planned_receipt_to,'2026-12-10');
      context.filters.receiptFrom='2026-12-20';
      assert.equal(method('computed','invalidReceiptRange').call(context),true);
    });
  }

}
