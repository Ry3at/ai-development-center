import {Component, input, output, signal, OnChanges} from '@angular/core';
import {Policy, Scope} from './management';

interface Project { origin?:{parent:string;mission:string;revision:number;job:string}; name:string; base:string; files:string[]; missions:string[] }
interface Preview { name:string; text:string; truncated:boolean }
interface Target { name:string; role:string; check:string; suite:string; prompt:string }

function target(name=''):Target {
  const ext=name.split('.').pop()?.toLowerCase();
  const check=ext==='py'?'python':ext==='json'||ext==='csv'?ext:'text';
  const role=['txt','md','rst'].includes(ext||'')?'documents':['csv','json'].includes(check)?'data':'software';
  return {name,role,check,suite:'',prompt:''};
}

function encode(file:File,name=file.name):Promise<{name:string;data:string}> {
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve({name,data:String(reader.result).split(',')[1]});
    reader.onerror=()=>reject(Error('Could not read '+file.name));
    reader.readAsDataURL(file);
  });
}

@Component({selector:'project-workspace',templateUrl:'./workspace.html'})
export class ProjectWorkspace implements OnChanges {
  scope=input.required<Scope>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  missions=input.required<{name:string;state:string}[]>();
  open=output<string>();
  created=output<string>();
  projects=signal<Project[]>([]);
  selected=signal<Project|null>(null);
  preview=signal<Preview|null>(null);
  busy=signal('');
  error=signal('');
  projectId='';
  folder:{file:File;name:string;selected:boolean}[]=[];
  omitted=0;
  filter='';
  name='';title='';goal='';
  live=false;
  workers=1;
  tokens='';cost='';
  models:Record<string,string>={};
  outputs=[target()];
  readonly keys=Object.keys;
  private sequence=0;

  ngOnChanges(changes:Record<string,unknown>){
    if(changes['scope'])void this.load(this.selected()?.name);
  }
  async load(name?:string){
    const seq=++this.sequence;
    try{
      const data=await this.request()('workspace') as Project[];
      if(seq!==this.sequence)return;
      this.projects.set(data);
      const project=data.find(p=>p.name===name)||data[0]||null;
      if(name===project?.name && name===this.selected()?.name)this.selected.set(project);
      else this.choose(project);
    }catch(e){this.error.set(String(e));}
  }
  choose(project:Project|null){
    this.selected.set(project);
    this.error.set('');this.preview.set(null);
    this.projectId=this.name=this.title=this.goal=this.tokens=this.cost='';
    this.models={};this.live=false;this.workers=1;
    this.outputs=[target()];
    this.folder=[];this.omitted=0;this.filter="";
  }
  status(name:string){return this.missions().find(m=>m.name===name)?.state.replaceAll('_',' ');}
  async run(message:string,work:()=>Promise<void>){
    if(this.busy())return;
    this.busy.set(message);this.error.set('');
    try{await work();}catch(e){this.error.set(String(e));}
    finally{this.busy.set('');}
  }
  listFolder(files:FileList|null){
    this.folder=[];this.filter='';this.omitted=0;
    for(const file of Array.from(files||[])){
      const parts=file.webkitRelativePath.split('/').slice(1);
      const name=parts.join('/');
      if(!name||parts.length>16||file.size>8388608||file.size===0||
          parts.some(p=>!p||/^[.-]/.test(p)||/^(node_modules|__pycache__|opencode\.jsonc?|agents\.md|claude\.md)$/i.test(p))){
        this.omitted++;continue;
      }
      this.folder.push({file,name,selected:false});
    }
    this.folder.sort((a,b)=>a.name.localeCompare(b.name));
  }
  visibleFiles(){
    const term=this.filter.trim().toLowerCase();
    return this.folder.filter(f=>f.name.toLowerCase().includes(term)).slice(0,200);
  }
  chosen(){return this.folder.filter(f=>f.selected);}
  create(files:FileList|null){
    void this.run('Saving local snapshot…',async()=>{
      const selection=[...Array.from(files||[],file=>({file,name:file.name})),...this.chosen()];
      if(selection.length>64||selection.some(f=>f.file.size>8388608)||selection.reduce((s,f)=>s+f.file.size,0)>16777216)
        throw Error('Choose up to 64 files, 8 MiB each and 16 MiB total.');
      const project=this.projectId.trim();
      await this.request()('workspace',{action:'import',project,files:await Promise.all(selection.map(f=>encode(f.file,f.name)))});
      await this.load(project);
    });
  }
  inspect(project:Project,index:number){
    this.preview.set(null);
    void this.run('Reading snapshot…',async()=>{
      const data=await this.request()('workspace/'+project.name+'/files/'+index) as Preview;
      this.preview.set({...data,name:project.files[index]});
    });
  }
  assign(name:string){
    const empty=this.outputs.findIndex(t=>!t.name&&!t.prompt);
    if(name&&empty>=0)this.outputs[empty]=target(name);
    else this.outputs.push(target(name));
  }
  assigned(name:string){return this.outputs.some(t=>t.name===name);}
  suites(p:Project){
    return p.files.filter(file=>/(^|\/)test_[a-zA-Z0-9_]+\.py$/.test(file)&&!this.assigned(file));
  }
  routes(){
    return [...new Set([...(this.live?['planner']:[]),...this.outputs.map(t=>t.role),'debug','review'])];
  }
  plan(p:Project){
    const model=this.models['planner']||this.scope().models[0];
    if(this.live&&!confirm('Send the objective, output names and specialist roles to '+model+' via OpenCode? This can incur charges. File contents stay local during planning.'))return;
    void this.run(this.live?'Planning with OpenCode…':'Saving draft…',async()=>{
      const models=Object.fromEntries(this.routes().filter(r=>this.models[r]).map(r=>[r,this.models[r]]));
      const policy:Policy={workers:this.workers,models};
      if(this.tokens)policy.token_limit=Number(this.tokens);
      if(this.cost)policy.cost_limit_usd=Number(this.cost);
      const name=this.name.trim();
      await this.request()('workspace',{action:'plan',project:p.name,base:p.base,name,title:this.title.trim(),
        goal:this.goal.trim(),mode:this.live?'live':'offline',policy,
        outputs:this.outputs.map(({suite,...t})=>({...t,prompt:this.live?'':t.prompt.trim(),
          ...(t.check==='unittest'?{suite}:{})}))});
      this.choose(p);
      this.created.emit(name);
    });
  }
}
