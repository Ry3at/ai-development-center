import {Component, input, output, signal, OnChanges} from '@angular/core';

interface Revision {
  revision:number; state:string; job:string|null;
  events:{ts:number; action:string}[];
  attempts:{task:string; n:number; role:string; reason:string}[];
  budget_stop:string|null;
}
interface History {
  revision:number; base:number|null; revisions:Revision[];
  changes:{task:string; field:string; before:unknown; after:unknown}[];
}

@Component({selector:'mission-history',templateUrl:'./history.html'})
export class MissionHistory implements OnChanges {
  name=input.required<string>();
  revision=input.required<number>();
  state=input.required<string>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  openJob=output<string>();
  history=signal<History|null>(null);
  loading=signal(false);
  error=signal('');
  private requestId=0;
  ngOnChanges(){
    this.history.set(null);
    void this.load();
  }
  async load(base?:string){
    const id=++this.requestId;
    this.loading.set(true);
    this.error.set('');
    try{
      const data=await this.request()('management/'+this.name()+'/history'+(base?'?base='+base:'')) as History;
      if(id!==this.requestId)return;
      if(data.revision!==this.revision())throw Error('The active revision changed. Reopen history.');
      this.history.set(data);
    }catch(error){if(id===this.requestId){this.error.set(String(error));this.history.set(null);}}
    finally{if(id===this.requestId)this.loading.set(false);}
  }
  time(ts:number){return new Date(ts*1000).toLocaleString();}
  display(value:unknown){
    if(value===null)return 'Absent';
    if(typeof value==='string')return value;
    if(Array.isArray(value)&&value.every(v=>typeof v==='string'))return value.join(', ')||'None';
    return JSON.stringify(value,null,2);
  }
  label(field:string){
    return ({prompt:'Instructions',depends_on:'Prerequisites',files:'Editable files',
      checks:'Checks',role:'Agent',task:'Task'} as Record<string,string>)[field]||field;
  }
}
