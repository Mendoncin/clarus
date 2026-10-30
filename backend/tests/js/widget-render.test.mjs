import test from 'node:test';
import assert from 'node:assert/strict';
import { makeRenderer, foreground } from '../../apps/widget/static/widget/js/render.js';
function element(tag='div') {return {tag,textContent:'',children:[],style:{setProperty(){}},setAttribute(){},replaceChildren(){this.children=[];},append(...children){this.children.push(...children);},scrollHeight:100,scrollTop:0,clientHeight:100};}
test('greeting, answer, question and source HTML-like strings remain text with correct roles',()=>{
  const ids=new Map();const document={documentElement:element(),getElementById:id=>{if(!ids.has(id))ids.set(id,element());return ids.get(id);},createElement:element};
  const malicious='<img src=x onerror=alert(1)>';
  const render=makeRenderer(document,{name:malicious,greeting:malicious,primary_color:'#ffffff'});
  render({open:true,messages:[{id:1,role:'user',content:malicious,sources:[]},{id:2,role:'assistant',content:malicious,sources:[{document_name:malicious}]}],draft:'',credential:null});
  assert.equal(ids.get('greeting').textContent,malicious);assert.equal(ids.get('name').textContent,malicious);
  const messages=ids.get('messages').children;assert.equal(messages[0].className,'message user');assert.equal(messages[1].className,'message assistant');
  assert.equal(messages[0].children[1].textContent,malicious);assert.equal(messages[1].children[3].children[0].textContent,malicious);
  assert.equal(foreground('#ffffff'),'#000000');assert.equal(foreground('#000000'),'#ffffff');
});
