import {Component, computed, input, output, signal} from '@angular/core';

export interface QueueJob {
  id:string; title:string; state:string; mission:string|null; revision:number|null;
  recovery:boolean; pick:string|null; hold:string; isolated:boolean; isolated_worker:boolean; managed:boolean;
}
interface Schedule {
  id:string; kind:'project'|'mission'; name:string; due:number; priority:number; minutes:number;
  runs:number; count:number; job:string|null; state:string; paused:boolean; editable:boolean; version:number;
}
interface Registration {id:string; name:string; base:string; model:string; attempts:number}
export interface PortfolioData {
  project:Registration|null;
  schedules:Schedule[];
  jobs:QueueJob[];
  decisions:{name:string;revision:number;state:string}[];
}
interface Draft {
  job?:QueueJob; project?:Registration; version:number; when:string; priority:number;
  runs:number; minutes:number; nonce:string;
}

@Component({selector:'portfolio-panel',templateUrl:'./portfolio.html'})
export class PortfolioPanel {
  info=input.required<PortfolioData>();
  request=input.required<(path:string,body?:object,key?:string)=>Promise<unknown>>();
  reload=input.required<()=>Promise<void>>();
  openMission=output<string>();
  openJob=output<string>();
  draft=signal<Draft|null>(null);
  busy=signal(false);
  message=signal('');
  error=signal('');
  waiting=computed(()=>this.info().jobs.filter(j=>j.state==='QUEUED'&&j.managed));
  schedule(job:QueueJob){return this.info().schedules.find(s=>s.id===job.id);}
  time(epoch:number){return new Date(epoch*1000).toISOString().slice(0,19).replace('T',' ')+' UTC';}
  edit(job?:QueueJob,project?:Registration){
    const schedule=job?this.schedule(job):undefined;
    this.message.set('');this.error.set('');
    this.draft.set({job,project,version:schedule?.version||0,priority:schedule?.priority??50,
      when:schedule?new Date(schedule.due*1000).toISOString().slice(0,19):'',
      minutes:1440,runs:2,nonce:crypto.randomUUID()});
  }
  save(event:Event,d:Draft){
    event.preventDefault();
    const due=d.when?Date.parse(d.when+'Z')/1000:Math.floor(Date.now()/1000);
    if(!Number.isInteger(due)){this.error.set('Enter a valid UTC time.');return;}
    const target=d.job?d.job.mission+' r'+d.job.revision+' · '+d.job.id:
      d.project!.name+' at '+d.project!.base.slice(0,12)+' · '+d.project!.model+
      '\n'+d.runs+' runs every '+d.minutes+' minutes, up to '+d.project!.attempts+' attempts per task.';
    if(!confirm('Schedule '+target+'\nFirst eligible '+this.time(due)+', priority '+d.priority+
      '. A live runner may send project contents to the provider and incur charges.'))return;
    if(d.job){
      void this.send({action:'schedule',job:d.job.id,mission:d.job.mission,revision:d.job.revision,
        priority:d.priority,due,version:d.version},'Mission schedule saved.');
    }else{
      void this.send({action:'series',registration:d.project!.id,priority:d.priority,due,
        runs:d.runs,minutes:d.minutes},'Project schedule saved.',d.nonce);
    }
  }
  change(s:Schedule,job?:QueueJob){
    const verb=s.paused?'resume':'pause';
    if(s.paused&&!confirm('Resume scheduling '+s.name+'? Eligible live jobs may share project content and incur charges.'))return;
    const body=job?{action:verb+'_schedule',mission:job.mission,revision:job.revision,job:job.id}:
      {action:verb+'_series',registration:this.info().project!.id,id:s.id};
    void this.send({...body,version:s.version},s.paused?'Schedule enabled.':'Schedule paused.');
  }
  async send(body:object,notice:string,key=''){
    if(this.busy())return;
    this.busy.set(true);this.error.set('');this.message.set('');
    try{
      await this.request()('management',body,key);
      this.draft.set(null);this.message.set(notice);
    }catch(error){this.error.set(String(error));}
    finally{await this.reload()();this.busy.set(false);}
  }
}
