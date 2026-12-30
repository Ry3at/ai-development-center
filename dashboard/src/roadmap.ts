import {Component, computed, input, OnChanges, OnDestroy, output, signal} from '@angular/core';

interface Item {milestone:string;request:string}
interface TaskRef {mission:string;revision:number;job:string|null}
interface Run {
  id:string;root:string;project:string;state:string;phase:string;stopping?:boolean;reason?:string;
  approval:string;milestone:string;model:string;started:number;ended?:number;count:number;accepted:number;
  tokens:number;cost:number;unknown_cost:boolean;history:{mission:string;job?:string;accepted:boolean}[];
  limits:{seconds:number;token_limit:number;cost_limit_usd?:number;workers:number;rounds:number};
}
interface Board {
  run?:Run;
  version:number; mode:string; pending:Item[];
  completed:(Item&TaskRef&{project:string})[];
  active:(TaskRef&{state:string})|null; successor:string|null;
}

@Component({selector:'project-roadmap',templateUrl:'./roadmap.html'})
export class ProjectRoadmap implements OnChanges, OnDestroy {
  project=input.required<{name:string;base:string;files:string[]}>();
  maxRounds=input.required<number>();
  model=input.required<string>();
  active=input.required<boolean>();
  busy=input.required<boolean>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  prepare=output<string>();
  navigate=output<string>();
  inspect=output<string>();
  updateRun=output<string>();
  data=signal<Board|null>(null);
  loading=signal(false);
  error=signal('');
  linked=signal<number|undefined>(undefined);
  editing=signal(false);
  goal='';
  mode='step';
  items:Item[]=[];
  automatic=false;
  quantity=1;
  minutes='30';tokens='50000';dollars='';workers='1';rounds='0';
  authorized=false;
  running=computed(()=>this.data()?.run?.state==='RUNNING');
  available=computed(()=>{
    const list=this.data()?.pending||[];
    const group:Item[]=[];
    for(const item of list){
      if(item.milestone!==list[0].milestone||group.length===6)break;
      group.push(item);
    }
    return group;
  });
  private lastUpdate='';
  private polling=false;
  private timer=window.setInterval(()=>{
    if(this.active()&&this.running()&&!this.loading()&&!this.polling)void this.load(undefined,true);
  },1500);
  ngOnDestroy(){window.clearInterval(this.timer);}
  selected(){return this.available().slice(0,this.automatic?this.quantity:1);}
  elapsed(run:Run){return Math.max(0,Math.floor(((run.ended??Date.now()/1000)-run.started)/60));}
  start(){
    const board=this.data();
    if(!this.authorized||!board||this.running()||this.loading()||this.linked())return;
    const items=this.selected(),model=this.model(),automatic=this.automatic;
    const limits={mode:'automatic',seconds:Number(this.minutes)*60,rounds:Number(this.rounds),workers:Number(this.workers),
      token_limit:Number(this.tokens),...(this.dollars?{cost_limit_usd:Number(this.dollars)}:{})};
    if(!confirm('Authorize '+model+' via OpenCode to plan and execute '+items.length+' item(s) in '+this.project().name+
      '? Workers can access the entire project. This can incur charges.\n'+
      (automatic?'Accept passing results after independent review and continue without prompting.':'Stop for human acceptance.')+
      '\n'+this.minutes+' minutes · '+this.tokens+' tokens · '+(this.dollars?'USD '+this.dollars:'no USD limit')+
      '\n'+items.map((item,i)=>(i+1)+'. '+item.request).join('\n')))return;
    this.authorized=false;
    void this.load({action:'run_milestone',items,model,limits,approved:true,approval:automatic?'milestone':'review'});
  }
  stop(run:Run){
    if(confirm('Stop this milestone and interrupt active work? Previously accepted results remain available.'))
      void this.load({action:'stop_milestone',id:run.id});
  }
  count=computed(()=>{
    const b=this.data();
    return b?b.completed.length+Number(b.active?.state==='ACCEPTED'):0;
  });
  total=computed(()=>{const b=this.data();return b?b.completed.length+b.pending.length:0;});
  ngOnChanges(){
    if(this.active()&&!this.busy()&&!this.editing()&&!this.linked())void this.load();
  }
  async load(body?:{action:string;[key:string]:unknown},poll=false){
    if(this.loading())return;
    const p=this.project();
    if(poll)this.polling=true;else this.loading.set(true);
    this.error.set('');
    try{
      const path='workspace/'+p.name+'/roadmap';
      const control=body?.action==='stop_milestone';
      let answer=await this.request()(body?'workspace':path,body?{...body,project:p.name,
        ...(control?{}:{base:p.base,version:this.data()!.version})}:undefined);
      if(control||body?.action==='run_milestone')answer=await this.request()(path);
      if(poll&&this.loading())return;
      if(body?.action==='propose_roadmap'){
        this.items=(answer as {items:Item[]}).items;
      }else if(body?.action==='advance_roadmap'){
        this.navigate.emit((answer as {project:string}).project);
      }else{
        const board=answer as Board;
        if(this.data()?.version!==board.version){
          this.authorized=false;this.automatic=false;this.quantity=1;
        }
        this.data.set(board);this.editing.set(false);this.linked.set(undefined);
        if(board.run){
          const last=board.run.history.at(-1)?.mission||'';
          const key=board.run.id+last+board.run.state;
          if(key!==this.lastUpdate){
            this.lastUpdate=key;
            this.updateRun.emit(last);
          }
        }
      }
    }catch(e){this.error.set(String(e));}
    finally{if(poll)this.polling=false;else this.loading.set(false);}
  }
  edit(b:Board){
    this.mode=b.mode;this.items=b.pending.map(item=>({...item}));
    this.editing.set(true);
  }
  add(){
    this.items.push({milestone:this.items.at(-1)?.milestone||'',request:''});
  }
  move(index:number,offset:number){
    const [item]=this.items.splice(index,1);
    this.items.splice(index+offset,0,item);
  }
  propose(){
    if(!this.goal.trim())return;
    if(!confirm('Send only the goal below to '+this.model()+' through OpenCode? This can incur charges. The proposed items replace the unsaved list for review. Saved items stay unchanged until you save.\n\n'+this.goal))return;
    void this.load({action:'propose_roadmap',model:this.model(),approved:true,goal:this.goal});
  }
  save(){
    if(!this.items.length&&this.data()?.pending.length&&!confirm('Remove all upcoming roadmap items?'))return;
    void this.load({action:'save_roadmap',items:this.items,mode:this.mode});
  }
  transition(action:'advance_roadmap'|'release_roadmap'){
    const {mission,revision,job}=this.data()!.active!;
    if(action==='release_roadmap'&&!confirm('Unlink the unsuccessful mission? Its history stays available.'))return;
    void this.load({action,mission,revision,job});
  }
}
