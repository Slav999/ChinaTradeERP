import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
import {parse as parseSfc} from '@vue/compiler-sfc';
import {parse as parseTemplate,compile} from '@vue/compiler-dom';

const componentSource=await readFile(new URL('../src/components/MobileRecordCard.vue',import.meta.url),'utf8');
const makeRender=template=>new Function('Vue',compile(template,{mode:'function',prefixIdentifiers:true}).code)(Vue);
let cardProps;
new Function('defineProps','defineEmits',parseSfc(componentSource).descriptor.scriptSetup.content)(value=>{cardProps=value;},()=>{});
const MobileRecordCard={props:cardProps,emits:['open'],render:makeRender(parseSfc(componentSource).descriptor.template.content)};
const moneySource=await readFile(new URL('../src/utils/cardMoney.js',import.meta.url),'utf8');
const {formatCardMoney}=await import('data:text/javascript;base64,'+Buffer.from(moneySource).toString('base64'));
function mobileSlot(node) {
  if(node.type===1 && node.tag==='template' && node.props.some(prop=>prop.type===7 && prop.name==='slot' && prop.arg?.content==='mobile'))return node.loc.source;
  for(const child of node.children||[]){const found=mobileSlot(child);if(found)return found;}
}
function context(prices=true) {
  const product={id:1,name:'Sample product',sku:'SKU-1',supplier:{name:'Factory A'},sale_price:'500',purchase_price:'100',unit:{name:'pcs'},category:{name:'Parts'},is_archived:false};
  const item={id:23,order_number:'23',created_at:'2026-11-20',customer:{name:'Buyer A'},supplier:{name:'Factory A'},status:{name:'Ready',color:'#123456'},amount_cny:'100',total_after_discount:'500',currency_code:'RUB',name:'Trading company',phone:'+123',is_supplier:true,unique_code:'C-1'};
  const data={orders:[item],products:[product],counterparties:[item],stocks:[{id:1,product,quantity_available:5,quantity_expected:2,quantity_defective:1,stock_control:{status:'ok',status_label:'Ready'}}],selectedProductIds:[],isLoading:false,isSamples:false,canViewPurchasePrice:prices,canViewSalePrice:prices,canViewAnyProductPrice:prices,canManageOrders:true,canManageCounterparties:true,canManageWarehouse:true,canManageProducts:true,isCompanyAdmin:true,companyCurrencyCode:'RUB',companyCurrencySymbol:'₽',formatCardMoney,formatDate:value=>value||'',formatMoney:(value,symbol)=>`${value} ${symbol}`,formatQty:value=>String(value),stockStatusClass:()=> 'text-bg-success'};
  data.isLastOpened=()=>false;
  for(const key of ['editOrder','deleteOrder','showQr','editProduct','showImage','restoreProduct','permanentlyDeleteProduct','archiveProduct','deleteProduct','editCounterparty','deleteCounterparty','openProductEditor','openWarehouseOperation','toggleProductSelection'])data[key]=()=>{};
  return data;
}
for(const page of ['SupplierOrdersPage','CustomerOrdersPage','ProductsPage','CounterpartyPage','WarehousePage']) {
  test(`${page} mobile slot renders real cards and independent actions without runtime warnings`,async()=>{
    const source=await readFile(new URL(`../src/views/${page}.vue`,import.meta.url),'utf8');
    const slot=mobileSlot(parseTemplate(parseSfc(source).descriptor.template.content));
    assert.ok(slot,'Page provides a mobile card slot');
    const body=slot.slice(slot.indexOf('>')+1,slot.lastIndexOf('</template>'));
    const warnings=[];
    async function render(prices,lastOpened=null){
      const app=Vue.createSSRApp({data:()=>({...context(prices),isLastOpened:id=>String(id)===String(lastOpened)}),render:makeRender('<section>'+body+'</section>')});
      app.component('MobileRecordCard',MobileRecordCard);
      // The application registers shared help components in main.js.
      app.component('HelpNextStep',{props:['topic'],render:()=>null});
      app.component('ChatShareButton',{render:()=>Vue.h('button',{type:'button'},'Share')});
      app.config.globalProperties.$t=value=>value;
      app.config.warnHandler=warning=>warnings.push(warning);
      return renderToString(app);
    }
    const html=await render(true);
    assert.ok(html.includes('mobile-record-card'));
    assert.ok(html.includes('record-actions'));
    assert.equal(html.includes('Open details'),false);
    assert.equal(html.includes('<table'),false);
    assert.deepEqual(warnings,[]);
    const marked=await render(true,page.includes('Orders') || page==='CounterpartyPage' ? 23 : 1);
    assert.ok(marked.includes('last-opened-record'),'The last opened mobile card receives its highlight');
    const main=html.match(/<button[^>]*class="record-main"[\s\S]*?<\/button>/)[0];
    assert.equal((main.match(/<button/g)||[]).length,1,'Actions must be outside the details button');
    if(page.includes('Orders')){
      assert.ok(html.includes('№23'));
      assert.ok(html.includes('2026-11-20'));
      const restricted=await render(false);
      assert.equal(restricted.includes('record-amount'),false,'Price permissions still apply on mobile');
    }
  });
}

test('money formatting preserves zero and distinguishes supplier and local customer currencies',()=>{
  assert.ok(formatCardMoney('0','CNY').includes('0'));
  assert.ok(formatCardMoney('500','RUB').includes('₽'));
  assert.ok(formatCardMoney('500','KZT').includes('₸'));
  assert.equal(formatCardMoney(null,'RUB'),'—');
});
