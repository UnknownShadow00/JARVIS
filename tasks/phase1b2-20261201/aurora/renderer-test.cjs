"use strict";
// Minimal DOM for the dependency-free controller tests. Native paint is exercised by gui-probe.
const {performance} = require("node:perf_hooks");
class Element {
  constructor(){this.children=[];this.textContent="";this.value="";this.dataset={};this.disabled=false;this.hidden=false;}
  append(...nodes){for(const node of nodes){node.parent=this;this.children.push(node);}}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(child=>child!==this);}
  removeAttribute(){}
  querySelectorAll(){return [];}
  cloneNode(){return new Element();}
  get lastChild(){return this.children.at(-1);}
  get firstElementChild(){return this.children[0];}
  get childElementCount(){return this.children.length;}
}
function controllerDOM(get) {
  const message=get("message");
  let child=null,text="";
  Object.defineProperty(message,"textContent",{get:()=>text,set:value=>{text=value;child=null;},configurable:true});
  Object.defineProperty(message,"lastChild",{get:()=>child});
  message.append=node=>{text=node.data;child={appendData:part=>{text+=part;}};};
  const document={getElementById:get,body:{dataset:{}},createElement:()=>new Element(),createTextNode:data=>({data})};
  get("user-card").hidden=true;get("assistant-card").hidden=true;
  return {document,performance,requestAnimationFrame:cb=>setImmediate(cb),Dashboard:{timings(){}}};
}
module.exports={Element,controllerDOM};
