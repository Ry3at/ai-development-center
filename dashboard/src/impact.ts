import {Component,computed,input,output,signal,OnInit} from '@angular/core';

export interface Handoff {task:string;needs:string;path:string;source:string;conflict:boolean}
interface Target {
  path:string;task:string;operation:'create'|'edit';examples:string[];
  consumers:{path:string;via:string[];task:string|null}[];
  tests:{path:string;via:string[];runner:string|null;reason:'import'|'assigned'|'name'|'target'}[];
}
interface Report {
  mission:string;revision:number;base:string;targets:Target[];
  outside:string[];unplanned:string[];gaps:string[];limits:{path:string;reason:string}[];
  handoffs:Handoff[];
}

@Component({selector:'plan-impact',templateUrl:'./impact.html'})
export class PlanImpact implements OnInit {
  review=input.required<{name:string;revision:number;base:string}>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  editable=input.required<boolean>();
  preview=output<Handoff[]>();
  data=signal<Report|null>(null);
  loading=signal(false);
  error=signal('');
  suggestions=computed(()=>this.data()?.handoffs.filter(h=>!h.conflict)??[]);
  edits=computed(()=>this.data()?.targets.filter(t=>t.operation==='edit').length??0);
  reasons={name:'Matching name only',import:'Import link',assigned:'Assigned suite',target:'Test target'};
  ngOnInit(){void this.load();}
  async load(){
    if(this.loading())return;
    this.loading.set(true);this.error.set('');
    const r=this.review();
    try{
      const data=await this.request()('workspace/'+r.name+'/impact/'+r.revision) as Report;
      if(data.mission!==r.name||data.revision!==r.revision||data.base!==r.base)
        throw Error('Plan changed. Reopen the review.');
      this.data.set(data);
    }catch(e){this.error.set(String(e));}
    finally{this.loading.set(false);}
  }
}
