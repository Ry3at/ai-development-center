import {ExecutionForecast,Criterion} from './forecast';
import {PlanImpact,Handoff} from './impact';
import {ChangeDiff} from './diff';
import {Component, input, output, signal, OnChanges, SimpleChanges} from '@angular/core';

import {MissionHistory} from './history';

export interface Policy {
  models?:Record<string,string>; workers?:number; token_limit?:number; cost_limit_usd?:number; recover_abandoned?:boolean;
}
export interface Scope {
  attempts?:number;
  workspace?:boolean;root:string; model_options:Record<string,string[]>; members:Record<string,number>; models:string[]; workers:Record<string,string>;
}
export interface Loop {
  mode:'automatic'|'checkpoint';rounds:number;seconds:number;used:number;
  history:{attempt:number;owners:string[];decision:string}[];
}
interface Stage {
  id:string; role:string; files:string[]; depends_on:string[]; prompt:string; checks:string[][];
}
interface Review {
  roadmap?:{milestone:string;position:number;mode:string;supervision?:string};
  team?:{roles:string[];levels:string[][]};
  project_notes?:{id:number;version:number;text:string}[];
  loop?:Loop;
  name:string; revision:number; state:string; job:string|null; model:string; attempts:number;
  behavior?:{examples:{entry:string;args:string[];expect:string}[];suites:string[];grouped?:boolean;angular?:boolean;
    requests?:{entry:string;method:string;path:string;body:unknown;status:number;expect:unknown}[]};
  baseline?:{entry:string;total:number;passed:number}[];
  evidence?:{comparison?:{preserved:number;fixed:number;regressed:number;unresolved:number;missing:number;added:number};attempt:number;step:number;kind:string;entry:string;status:string;total:number;passed:number;line:number}[];
  project?:string;inputs?:string[];workflow?:{id:string;version:number};
  base:string; isolated:boolean; policy:Policy; lesson_ids:number[]; patch?:string; digest?:string;
  spec:{title:string; tasks:Stage[]; checks:string[][]};
}
interface Draft {
  name:string; title:string; goal:string; live:boolean;
  prompts:Record<string,string>; assignments:Record<string,string>; models:Record<string,string>;
  workers:number; tokens:string; cost:string; recovery:boolean;
}
export interface Change { name:string; job?:string|null; action:string; roadmap?:{project:string;paused?:boolean;retry?:boolean} }

@Component({imports:[MissionHistory,ChangeDiff,PlanImpact,ExecutionForecast],selector:'mission-manager',templateUrl:'./management.html'})
export class MissionManager implements OnChanges {
  scope=input.required<Scope>();
  name=input.required<string>();
  revision=input.required<number>();
  state=input.required<string>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  changed=output<Change>();
  openJob=output<string>();
  showHistory=signal(false);
  edits=signal<Record<string,{prompt:string;depends_on:string[];role?:string}>|null>(null);
  busy=signal(false);
  message=signal('');
  review=signal<Review|null>(null);
  draft=signal<Draft|null>(null);
  proposedOrder='';
  amended='';
  reason='';
  checked=false;
  readonly keys=Object.keys;
  readonly json=JSON.stringify;
  private sequence=0;
  ngOnChanges(changes:SimpleChanges){
    if(changes['name']||changes['revision']||(changes['state']&&!this.draft()))this.close();
  }
  close(){
    ++this.sequence;
    this.review.set(null);this.draft.set(null);this.message.set('');
    this.checked=false;this.reason='';this.proposedOrder='';this.amended='';
    this.edits.set(null);this.showHistory.set(false);
  }
  async inspect(mode:'create'|'review'|'revise'){
    if(this.busy())return;
    this.close();
    const seq=this.sequence;
    this.busy.set(true);
    try{
      const data=await this.request()('management/'+this.name()) as Review;
      if(seq!==this.sequence)return;
      if(data.state!==this.state()||data.revision!==this.revision())throw Error('Mission changed. Refresh the review.');
      this.review.set(data);
      if(mode==='revise'){
        this.editPlan(data);
      }else if(mode==='review'){
        this.showHistory.set(data.revision>1);
      }else{
        const assignments:Record<string,string>={}, prompts:Record<string,string>={};
        for(const t of data.spec.tasks.filter(t=>t.files.length)){
          assignments[t.id]=t.role;prompts[t.id]=t.prompt;
        }
        this.draft.set({name:'',title:data.spec.title,goal:data.spec.tasks.find(t=>t.id==='mission-review')!.prompt,
          live:false,assignments,prompts,models:{...data.policy.models},workers:data.policy.workers||1,
          tokens:String(data.policy.token_limit??''),cost:String(data.policy.cost_limit_usd??''),
          recovery:data.policy.recover_abandoned??false});
      }
    }catch(e){if(seq===this.sequence)this.message.set(String(e));}
    finally{this.busy.set(false);}
  }
  editPlan(r:Review,proposals:Handoff[]=[],criteria:Criterion[]=[]){
    if(this.review()!==r)return;
    this.checked=false;
    this.edits.set(Object.fromEntries(r.spec.tasks.filter(t=>t.files.length).map(t=>
      [t.id,{prompt:t.prompt,depends_on:[...t.depends_on],role:r.team?t.role:undefined}])));
    for(const c of criteria)this.edits()![c.task].prompt+='\n\n'+c.instruction;
    this.amended=[...new Set(criteria.map(c=>c.task))].join(', ');
    const added=[];
    for(const {task,needs} of proposals){
      if(this.edits()![task].depends_on.includes(needs)||this.cyclic(task,needs))continue;
      this.toggle(task,needs);
      added.push(task+' after '+needs);
    }
    this.proposedOrder=added.join(', ');
  }
  mayReplan(){return ['REJECTED','FAILED','CANCELLED','MISSING'].includes(this.state());}
  suite(t:Stage){return t.files.some(f=>/(^|\/)test_[a-zA-Z0-9_]+\.py$/.test(f));}
  stage(r:Review,id:string){return r.spec.tasks.find(t=>t.id===id)!;}
  cyclic(id:string,parent:string){
    const edits=this.edits()!;
    const seen=new Set<string>(), stack=[parent];
    while(stack.length){
      const key=stack.pop()!;
      if(key===id)return true;
      if(!seen.has(key)){seen.add(key);stack.push(...edits[key].depends_on);}
    }
    return false;
  }
  toggle(id:string,parent:string){
    const edit=this.edits()![id];
    if(edit.depends_on.includes(parent))edit.depends_on=edit.depends_on.filter(p=>p!==parent);
    else if(!this.cyclic(id,parent))edit.depends_on=[...edit.depends_on,parent];
  }
  revise(r:Review,live:boolean){
    if(live&&!confirm('Send the original goal, targets, roles, selected lessons, previous graph and attempt outcomes to '+
      (r.policy.models?.['planner']||r.model)+'? Local edits are excluded. Planning may incur charges.'))return;
    void this.send(r,'revise',{job:r.job,mode:live?'live':'offline',updates:live?{}:this.edits()});
  }
  routes(d:Draft){
    const roles=new Set([...Object.values(d.assignments),'review']);
    if(roles.has('software')||roles.has('ai'))roles.add('debug');
    if(d.live)roles.add('planner');
    return [...roles];
  }
  create(event:Event,r:Review,d:Draft){
    event.preventDefault();
    const policy:Policy={workers:d.workers,models:{},recover_abandoned:d.recovery};
    if(d.tokens)policy.token_limit=Number(d.tokens);
    if(d.cost)policy.cost_limit_usd=Number(d.cost);
    for(const role of this.routes(d)){
      if(d.models[role])policy.models![role]=d.models[role];
    }
    if(d.live&&!confirm('Send the objective, target names and assignments to '+(d.models['planner']||r.model)+
        ' for planning? This can incur charges outside the execution budget.'))return;
    void this.send(r,'create',{name:d.name,title:d.title,goal:d.goal,mode:d.live?'live':'offline',
      assignments:d.assignments,prompts:d.live?{}:d.prompts,policy});
  }
  ownerFiles(r:Review,ids:string[]){
    return r.spec.tasks.filter(t=>ids.includes(t.id)).flatMap(t=>t.files).join(', ');
  }
  repair(r:Review,approve:boolean){
    const round=r.loop?.history.at(-1);
    if(!round||round.decision!=='pending')return;
    const message=approve?'Authorize repairs to '+this.ownerFiles(r,round.owners)+
      '? Resume the job separately to start the debugger. Existing spending and time limits apply.':
      'Cancel this job and leave the original project unchanged? You can revise the plan afterward.';
    if(confirm(message))void this.send(r,approve?'approve_repairs':'cancel_repairs',{job:r.job,attempt:round.attempt});
  }
  existingSuites(r:Review){
    return r.behavior?.suites.filter(f=>r.inputs?.includes(f)&&!r.spec.tasks.some(t=>t.files.includes(f)))||[];
  }
  async baseline(r:Review){
    if(this.busy()||!confirm('Run the following saved tests offline before any worker edits?\n'+
      this.existingSuites(r).join('\n')+'\nOnly run trusted projects. A successful baseline is fixed for this revision.'))return;
    const seq=this.sequence;
    this.busy.set(true);this.checked=false;this.message.set('');
    try{
      const data=await this.request()('workspace',{action:'baseline',mission:r.name,revision:r.revision,base:r.base,
        approved:true}) as Pick<Review,'baseline'>;
      if(seq===this.sequence)this.review.set({...r,baseline:data.baseline});
    }catch(e){if(seq===this.sequence)this.message.set(String(e));}
    finally{this.busy.set(false);}
  }
  decide(r:Review,action:'approve'|'accept'|'reject'){
    if(action!=='reject'&&!this.checked)return;
    const label=r.name+' revision '+r.revision;
    const question=action==='approve'?'Queue '+label+' for live execution? A live batch can send project contents to the selected models and incur charges.':
      action==='accept'?'Accept patch for '+r.job+'? Files will stay in the job directory.':'Reject '+label+'?';
    if(!confirm(question))return;
    void this.send(r,action,{job:r.job,...(action==='accept'?{digest:r.digest}:action==='reject'?{reason:this.reason}:{})});
  }
  async send(r:Review,action:string,fields:object){
    if(this.busy())return;
    this.busy.set(true);this.message.set('');
    const seq=this.sequence;
    try{
      const data=await this.request()('management',{mission:r.name,revision:r.revision,action,...fields}) as Change;
      if(seq===this.sequence)this.close();
      this.changed.emit({...data,action});
    }catch(e){if(seq===this.sequence)this.message.set(String(e));}
    finally{this.busy.set(false);}
  }
}
