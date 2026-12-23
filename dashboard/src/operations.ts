import {Component, computed, input, output, signal, OnInit, OnDestroy} from '@angular/core';

interface QueueJob {
  id:string; title:string; state:string; mission:string|null; revision:number|null;
  recovery:boolean; pick:string|null; hold:string; isolated:boolean; isolated_worker:boolean;
}
interface Overview {
  today:{
    day:string; tokens:number; token_limit:number|null; reported_cost:number; cost_limit:number|null;
    incomplete:number; unknown_cost:number; stop:string;
    agents:{role:string;model:string;tokens:number;calls:number}[];
  };
  roles:{role:string;active:number;ready:number;waiting:number;paused:number}[];
  jobs:QueueJob[];
  isolated_workers:boolean;
}

@Component({selector:'operations-panel',templateUrl:'./operations.html'})
export class OperationsPanel implements OnInit, OnDestroy {
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  managed=input.required<boolean>();
  openJob=output<string>();
  info=signal<Overview|null>(null);
  picks=signal<string[]>([]);
  busy=signal(false);
  error=signal('');
  notice=signal('');
  ordered=computed(()=>this.picks().map(p=>this.info()?.jobs.find(j=>j.pick===p)));
  private timer?:number;
  private serial=0;
  private reading=false;

  ngOnInit(){
    void this.refresh();
    this.timer=window.setInterval(()=>{if(!this.reading&&!this.busy())void this.refresh();},2000);
  }
  ngOnDestroy(){window.clearInterval(this.timer);++this.serial;}
  async refresh(){
    const seq=++this.serial;
    this.reading=true;
    try{
      const data=await this.request()('operations') as Overview;
      if(seq!==this.serial)return;
      this.error.set('');
      this.info.set(data);
      if(this.ordered().includes(undefined)){
        this.picks.set([]);
        this.notice.set('The queue changed. Select the jobs again.');
      }
    }catch(e){if(seq===this.serial)this.error.set(String(e));}
    finally{if(seq===this.serial)this.reading=false;}
  }
  toggle(p:string){
    this.notice.set('');
    this.picks.update(old=>old.includes(p)?old.filter(item=>item!==p):[...old,p]);
  }
  async start(){
    const picks=this.picks();
    if(!picks.length||this.busy()||this.error()||this.ordered().includes(undefined))return;
    const jobs=this.ordered().map(j=>(j!.pick!.startsWith('recover:')?'Recover ':'Run ')+j!.mission+
      ' r'+j!.revision+' · '+j!.id).join('\n');
    if(!confirm('Start this live batch in order? Workers may send project contents to the selected models and incur charges.\n\n'+jobs))return;
    this.busy.set(true);
    this.notice.set('');
    ++this.serial;
    try{
      await this.request()('management',{action:'batch',picks});
      this.picks.set([]);
      this.notice.set('Supervisor started. Check each job for progress or deferrals.');
    }catch(e){this.notice.set(String(e));}
    finally{this.busy.set(false);void this.refresh();}
  }
}
