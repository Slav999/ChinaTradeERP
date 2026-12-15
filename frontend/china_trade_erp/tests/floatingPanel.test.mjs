import assert from 'node:assert/strict';
import test from 'node:test';
import {readFile} from 'node:fs/promises';

const source=await readFile(new URL('../src/utils/floatingPanel.js',import.meta.url),'utf8');
const {floatingPanelPosition}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));

test('payment panel stays inside the viewport for left, right and mobile anchors',()=>{
  for(const [width,height,anchor] of [[1042,600,{right:356,bottom:96}],[1440,800,{right:1438,bottom:750}],[360,640,{right:250,bottom:110}],[600,320,{right:520,bottom:300}]]) {
    const style=floatingPanelPosition(anchor,width,height);
    const left=parseFloat(style.left),top=parseFloat(style.top),panelWidth=parseFloat(style.width),maxHeight=parseFloat(style.maxHeight);
    assert.ok(left>=12);assert.ok(left+panelWidth<=width-12);assert.ok(top>=12);assert.ok(top+maxHeight<=height-12);
  }
});
