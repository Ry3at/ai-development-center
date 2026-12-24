import {Component, input, OnInit, signal} from '@angular/core';

interface Hardware {
  cpu:number; available_mib:number; disk_gib:number;
  gpu:null|{name:string; free_mib:number; total_mib:number; utilization:number};
}
interface Profile {
  target:string; features:string[]; labels:string[]; split:string;
  training:number; holdout:number; seed:number|null; percent:number|null;
  distribution:{label:string; training:number; holdout:number}[];
}
interface Score {
  accuracy:number; correct:number; count:number; macro_f1:number;
  per_class:{label:string; support:number; precision:number; recall:number; f1:number}[];
  confusion:number[][];
}
const models={majority:'Majority class',centroid:'Nearest centroid',gaussian:'Gaussian naive Bayes'};
type Model=keyof typeof models;
interface Summary {
  name:string; dataset:string; device:string; variance_floor:number; split:string;
  accuracy:Record<Model,number>;
}
interface Report {
  name:string; dataset:string; test_file:string|null; device:string; variance_floor:number;
  base:string; created:number; profile:Profile; scores:Record<Model,Score>;
  usage:{seconds:number; cpu_seconds:number; peak_mib:number}; hardware:Hardware;
}

@Component({selector:'experiment-center',templateUrl:'./experiments.html'})
export class ExperimentCenter implements OnInit {
  project=input.required<{name:string; base:string; files:string[]}>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  hardware=signal<Hardware|null>(null);
  history=signal<Summary[]>([]);
  profile=signal<Profile|null>(null);
  report=signal<Report|null>(null);
  busy=signal('');
  error=signal('');
  model:Model='gaussian';
  readonly models=models;
  readonly keys=Object.keys(models) as Model[];
  files:string[]=[];
  dataset=''; holdout=''; target='label'; seed=42; percent=20;
  name=''; device='cpu'; floor=1e-9; compare='';

  ngOnInit(){
    this.files=this.project().files.filter(f=>f.toLowerCase().endsWith('.csv'));
    this.dataset=this.files.find(f=>/(^|\/)train\.csv$/i.test(f))||this.files[0]||'';
    this.refresh();
  }
  path(){return 'experiments/'+this.project().name;}
  async work(status:string,action:()=>Promise<void>){
    if(this.busy())return;
    this.error.set('');this.busy.set(status);
    try{await action();}catch(e){this.error.set(String(e));}finally{this.busy.set('');}
  }
  async load(){
    const data=await this.request()(this.path()) as {hardware:Hardware;history:Summary[]};
    this.hardware.set(data.hardware);this.history.set(data.history);
  }
  refresh(){
    void this.work('Checking local resources…',async()=>{
      await this.load();
      if(!this.report() && this.history().length)await this.read(this.history()[0].name);
    });
  }
  async read(name:string){
    this.report.set(await this.request()(this.path()+'/'+name) as Report);
    this.compare='';
  }
  open(name:string){void this.work('Verifying measurements…',()=>this.read(name));}
  options(){
    const {name,base}=this.project();
    return {project:name,base,dataset:this.dataset,holdout:this.holdout||null,target:this.target,
      seed:this.holdout?null:this.seed,percent:this.holdout?null:this.percent};
  }
  reset(){this.profile.set(null);this.error.set('');}
  validate(){
    this.reset();
    void this.work('Validating data and holdout…',async()=>{
      const data=await this.request()('workspace',{...this.options(),action:'validate_experiment'}) as
        {profile:Profile;hardware:Hardware};
      this.hardware.set(data.hardware);this.profile.set(data.profile);
    });
  }
  run(){
    const split=this.profile()?.split;
    if(!split)return;
    void this.work('Training and evaluating locally…',async()=>{
      const result=await this.request()('workspace',{...this.options(),action:'run_experiment',
        name:this.name,device:this.device,variance_floor:this.floor,split}) as Report;
      this.report.set(result);this.compare='';this.name='';
      await this.load();
    });
  }
  peers(r:Report){return this.history().filter(x=>x.name!==r.name && x.split===r.profile.split);}
  difference(r:Report,key:Model){
    const peer=this.peers(r).find(x=>x.name===this.compare);
    return peer?this.delta(r.scores[key].accuracy-peer.accuracy[key]):'—';
  }
  pct(n:number){return (n*100).toFixed(1)+'%';}
  delta(n:number){return (n>0?'+':'')+(n*100).toFixed(1)+' pp';}
  date(time:number){return new Date(time*1000).toLocaleString();}
  download(name:string){
    void this.work('Verifying evidence…',async()=>{
      const blob=await this.request()(this.path()+'/'+name+'/bundle') as Blob;
      const link=document.createElement('a');
      link.href=URL.createObjectURL(blob);
      link.download=name+'-evaluation.zip';link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    });
  }
}
