import {Component, input, output, signal, OnChanges, SimpleChanges} from '@angular/core';

export interface Policy {
  models?:Record<string,string>; workers?:number; token_limit?:number; cost_limit_usd?:number; recover_abandoned?:boolean;
}
export interface Scope {
  root:string; members:Record<string,number>; models:string[]; workers:Record<string,string>;
}
interface Stage {
  id:string; role:string; files:string[]; depends_on:string[]; prompt:string; checks:string[][];
}
interface Review {
  name:string; revision:number; state:string; job:string|null; model:string; attempts:number;
  base:string; isolated:boolean; policy:Policy; lesson_ids:number[]; patch?:string; digest?:string;
  spec:{title:string; tasks:Stage[]; checks:string[][]};
}
interface Draft {
  name:string; title:string; goal:string; live:boolean;
  prompts:Record<string,string>; assignments:Record<string,string>; models:Record<string,string>;
  workers:number; tokens:string; cost:string; recovery:boolean;
}
export interface Change { name:string; job?:string|null; action:string }

@Component({selector:'mission-manager',templateUrl:'./management.html'})
export class MissionManager implements OnChanges {
  scope=input.required<Scope>();
  name=input.required<string>();
  revision=input.required<number>();
  state=input.required<string>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  changed=output<Change>();
  busy=signal(false);
  message=signal('');
  review=signal<Review|null>(null);
  draft=signal<Draft|null>(null);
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
    this.checked=false;this.reason='';
  }
  async inspect(create:boolean){
    if(this.busy())return;
    this.close();
    const seq=this.sequence;
    this.busy.set(true);
    try{
      const data=await this.request()('management/'+this.name()) as Review;
      if(seq!==this.sequence)return;
      if(data.state!==this.state()||data.revision!==this.revision())throw Error('Mission changed. Refresh the review.');
      this.review.set(data);
      if(create){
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
