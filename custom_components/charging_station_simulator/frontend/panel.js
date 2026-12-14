class Dashboard extends HTMLElement {
 set hass(value) { this._hass=value; if(!this.timer && this.isConnected) this.connectedCallback(); }
 connectedCallback(){ if(this.timer)return; this.timer=setInterval(()=>this.refresh(),1500); this.refresh(); }
 disconnectedCallback(){clearInterval(this.timer);this.timer=null;}
 node(tag,text,parent){const n=document.createElement(tag);n.textContent=text;parent.append(n);return n;}
 async refresh(){if(!this._hass || this.busy || this.contains(document.activeElement))return;this.busy=true;try{const data=await this._hass.callWS({type:"charging_station_simulator/dashboard"});this.replaceChildren();this.style.padding="20px";this.style.display="block";for(const e of data){const section=this.node("section","",this);this.node("h2",e.name,section);
for(const a of ["start","stop"]){const b=this.node("button",a==="start"?"Exécuter":"Stop",section);b.onclick=()=>this.command(e,a);}
for(const c of e.rows){const row=this.node("p","",section);this.node("span",c.name+" | "+c.state+" | VE "+c.demand+" A | borne "+c.setpoint+" A | réel "+c.actual.toFixed(1)+" A | "+c.target+" kWh | restant "+c.remaining.toFixed(2)+" kWh ",row);for(const a of ["start","stop"]){const b=this.node("button",a,row);b.onclick=()=>this.command(e,a,c.id);}for(const [key,val] of [["demand",c.demand],["target",c.target]]){const input=this.node("input","",row);input.type="number";input.value=val;input.title=key;input.onchange=()=>this.command(e,"edit",c.id,{[key]:Number(input.value)});}}
}}catch(e){this.replaceChildren();this.node("p",String(e),this);}finally{this.busy=false;}}
async command(e,action,charger,extra={}){try{await this._hass.callWS({type:"charging_station_simulator/action",entry:e.id,action,...(charger===undefined?{}:{charger}),...extra});}catch(err){alert(err.message||String(err));}this.refresh();}
}
customElements.define("charging-station-simulator-panel",Dashboard);
