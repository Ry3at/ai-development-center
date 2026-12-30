import {Component,computed,input,output,signal} from '@angular/core';

export interface Criterion {task:string;path:string;reason:string;instruction:string}
interface Forecast {
  mission:string;revision:number;base:string;
  limit:number;configured:number;capacity:number;slots:number;warnings:string[];
  serial:string[][];parallel:string[][];suggested:string[][]|null;conflicts:boolean;
  usage:{calls:number;ceiling:number;tokens:number|null;cost:number|null;routes:{
    role:string;model:string;calls:number;samples:number;tokens:number|null;cost:number|null;
  }[]};
  budgets:{scope:string;unit:'tokens'|'cost';remaining:number|null;status:'unknown'|'exhausted'|'at_limit'|'below'}[];
  recommendations:Criterion[];
}

@Component({selector:'execution-forecast',templateUrl:'./forecast.html'})
export class ExecutionForecast {
  review=input.required<{name:string;revision:number;base:string;spec:{tasks:{id:string;prompt:string}[]}}>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  busy=input.required<boolean>();
  preview=output<Criterion[]>();
  data=signal<Forecast|null>(null);
  loading=signal(false);
  error=signal('');
  tabs=['Schedule','Usage and limits','Verification'];
  tab=signal('Schedule');
  selected=signal<Criterion[]>([]);
  statuses={unknown:'Insufficient data',exhausted:'Exhausted',at_limit:'Estimate reaches threshold',below:'Estimate below threshold'};
  tooLong=computed(()=>this.review().spec.tasks.some(task=>{
    const additions=this.selected().filter(c=>c.task===task.id);
    return additions.length&&[task.prompt,...additions.map(c=>c.instruction)].join('\n\n').length>16000;
  }));
  async load(){
    if(this.loading())return;
    this.loading.set(true);this.error.set('');this.data.set(null);this.selected.set([]);
    const r=this.review();
    try{
      const data=await this.request()('workspace/'+r.name+'/forecast/'+r.revision) as Forecast;
      if(data.mission!==r.name||data.revision!==r.revision||data.base!==r.base)
        throw Error('Plan changed. Reopen the review.');
      this.data.set(data);
    }catch{this.error.set('Forecast unavailable. Check the draft, project snapshot and local usage records.');}
    finally{this.loading.set(false);}
  }
  toggle(c:Criterion){
    this.selected.update(items=>items.includes(c)?items.filter(item=>item!==c):[...items,c]);
  }
  amount(n:number|null,unit:'tokens'|'cost'){
    if(n===null)return 'Unknown';
    if(unit==='tokens')return n.toLocaleString('en-US')+' tokens';
    if(n>0&&n<0.000001)return '< $0.000001';
    return '$'+n.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:6});
  }
}
