import {Task} from './graph';
import {NgTemplateOutlet} from '@angular/common';
import {ExperimentCenter} from './experiments';
import {ApplicationPreview} from './preview';
import {Component, computed, input, output, signal, OnChanges, viewChild} from '@angular/core';
import {WorkflowLibrary, Workflow, TemplateRef} from './workflows';
import {Policy, Scope} from './management';

interface Project { edit?:{parent:string;file:string}; origin?:{parent:string;mission:string;revision:number;job:string}; name:string; base:string; files:string[]; missions:string[] }
interface Turn {turn:number; request:string; reply:string; mission:string|null}
interface Thread {turns:Turn[]; parent:null|{mission:string; goal:string}}
interface Preview { name:string; text:string; truncated:boolean; editable:boolean }
interface Mission {name:string;title:string;state:string;revision:number;job:string|null;tasks:Task[]}
interface Delivery {mission:Mission; files:string[]; changed:string[]}
interface Entry {path:string;label:string;depth:number;index:number}
interface Target { name:string; role:string; check:string; suite:string; prompt:string; depends_on:string[] }

function target(name=''):Target {
  const ext=name.split('.').pop()?.toLowerCase();
  const check=ext==='py'?'python':ext==='json'||ext==='csv'?ext:'text';
  const role=['txt','md','rst'].includes(ext||'')?'documents':['csv','json'].includes(check)?'data':'software';
  return {name,role,check,suite:'',prompt:'',depends_on:[]};
}

function encode(file:File,name=file.name):Promise<{name:string;data:string}> {
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve({name,data:String(reader.result).split(',')[1]});
    reader.onerror=()=>reject(Error('Could not read '+file.name));
    reader.readAsDataURL(file);
  });
}

@Component({imports:[NgTemplateOutlet,WorkflowLibrary,ExperimentCenter,ApplicationPreview],selector:'project-workspace',templateUrl:'./workspace.html'})
export class ProjectWorkspace implements OnChanges {
  scope=input.required<Scope>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  active=input.required<boolean>();
  missions=input.required<Mission[]>();
  detail=input.required<{id:string;usage:{input:number;output:number;cost:number|null}}|null>();
  job=output<string>();
  open=output<string>();
  created=output<string>();
  drafted=output<string>();
  projects=signal<Project[]>([]);
  selected=signal<Project|null>(null);
  experiments=signal(false);
  manual=signal(false);
  thread=signal<Thread>({turns:[],parent:null});
  ready=signal(false);
  message='';
  context=false;
  uploaded=false;
  preview=signal<Preview|null>(null);
  edit=signal<string|null>(null);
  delivery=signal<Delivery|null>(null);
  application=signal(false);
  search=signal('');
  collapsed=signal(new Set<string>());
  focus=signal('');
  projectMissions=computed(()=>this.missions().filter(m=>this.selected()?.missions.includes(m.name)));
  accepted=computed(()=>this.projectMissions().filter(m=>m.state==='ACCEPTED'&&m.job));
  activity=computed<Mission|undefined>(()=>{
    const list=this.projectMissions();
    return list.find(m=>m.name===this.focus())||list.find(m=>m.tasks.some(t=>t.state==='RUNNING'))
      ||list.find(m=>m.name===this.thread().turns.at(-1)?.mission)||list[0];
  });
  passed=computed(()=>this.activity()?.tasks.filter(t=>t.state==='PASSED').length||0);
  usage=computed(()=>this.detail()?.id===this.activity()?.job?this.detail()?.usage:null);
  inventory=computed(()=>this.delivery()?.files||this.selected()?.files||[]);
  entries=computed(()=>{
    const result:Entry[]=[], seen=new Set<string>(), term=this.search().trim().toLowerCase();
    const sorted=this.inventory().map((path,index)=>({path,index})).sort((a,b)=>a.path<b.path?-1:1);
    for(const {path,index} of sorted){
      if(!path.toLowerCase().includes(term))continue;
      const parts=path.split('/');
      for(let depth=0;depth<parts.length;depth++){
        const key=parts.slice(0,depth+1).join('/');
        if(!seen.has(key)){
          result.push({path:key,label:parts[depth],depth,index:key===path?index:-1});
          seen.add(key);
        }
        if(!term&&this.collapsed().has(key))break;
      }
    }
    return result;
  });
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
  library=viewChild(WorkflowLibrary);
  workflow:TemplateRef|null=null;
  templateId='';description='';saved=signal('');
  readonly placeholder='{{objective}}';
  readonly keys=Object.keys;
  private sequence=0;

  ngOnChanges(changes:Record<string,unknown>){
    if(changes['scope'])void this.load(this.selected()?.name);
  }
  async load(name?:string,draft=''){
    const seq=++this.sequence;
    try{
      const data=await this.request()('workspace') as Project[];
      if(seq!==this.sequence)return;
      this.projects.set(data);
      const project=data.find(p=>p.name===name)||data[0]||null;
      if(project&&name===project.name && name===this.selected()?.name&&this.ready())this.selected.set(project);
      else await this.choose(project,project?.name===name?draft:'');
    }catch(e){this.error.set(String(e));}
  }
  async choose(project:Project|null,draft=''){
    ++this.sequence;
    this.manual.set(false);this.message=draft;this.uploaded=false;this.context=false;
    this.thread.set({turns:[],parent:null});this.ready.set(!project);
    this.experiments.set(false);
    this.selected.set(project);
    this.error.set('');this.resetSource();this.edit.set(null);this.focus.set('');
    this.projectId=this.name=this.title=this.goal=this.tokens=this.cost='';
    this.models={};this.live=false;this.workers=1;
    this.outputs=[target()];
    this.workflow=null;this.templateId=this.description='';this.saved.set('');
    void this.library()?.preview('');
    this.folder=[];this.omitted=0;this.filter="";
    if(project)await this.readThread(project);
  }
  async readThread(project:Project){
    const seq=this.sequence;
    try{
      const data=await this.request()('workspace/'+project.name+'/conversation') as Thread;
      if(seq!==this.sequence)return;
      this.thread.set(data);this.ready.set(true);
    }catch(e){if(seq===this.sequence)this.error.set(String(e));}
  }
  submitRequest(){
    const project=this.selected();
    if(project&&this.delivery()){
      if(this.edit()===null)void this.run('Preparing local follow-up…',()=>this.copyProject(project));
    }else this.develop();
  }
  develop(){
    if(this.delivery()||this.edit()!==null)return;
    const message=this.message.trim(), model=this.scope().models[0];
    if(!message||!this.ready()||this.busy())return;
    if(!this.selected()&&(this.uploaded||this.chosen().length)){
      this.error.set('Create the local project with your selected files before sending.');return;
    }
    const include=this.context;
    const files=this.selected()?.files||[];
    const detail=(files.length?' and these file names: '+files.join(', '):'')+
      (include?' plus the last three exchanges and any previous delivery objective':'');
    if(!confirm('Send your request'+detail+' to '+model+' via OpenCode? This can incur charges. File contents stay local during planning. No workers start.'))return;
    void this.run('Planning with OpenCode…',async()=>{
      if(!this.selected()){
        const project=this.projectId.trim()||'app-'+crypto.randomUUID().slice(0,8);
        await this.request()('workspace',{action:'import',project,files:[]});
        await this.load(project,message);
        if(!this.ready()||this.selected()?.name!==project)throw Error('Refresh the new project before planning.');
      }
      const p=this.selected()!;
      const {turns,parent}=this.thread();
      const reply=await this.request()('workspace',{action:'develop',project:p.name,base:p.base,
        request:message,model,context:include,turn:turns.at(-1)?.turn||0}) as Turn;
      if(this.selected()?.name!==p.name)return;
      this.thread.set({turns:[...turns.slice(-19),reply],parent});
      this.context=true;this.message='';
      if(reply.mission){this.focus.set(reply.mission);this.drafted.emit(reply.mission);}
    });
  }
  changes(name:string){return this.missions().find(m=>m.name===name)?.tasks.filter(t=>t.files.length)||[];}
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
      await this.load(project,this.message);
    });
  }
  resetSource(){
    this.preview.set(null);this.delivery.set(null);this.application.set(false);
    this.search.set('');this.collapsed.set(new Set());
  }
  toggleFolder(path:string){
    const closed=new Set(this.collapsed());
    if(!closed.delete(path))closed.add(path);
    this.collapsed.set(closed);
  }
  endpoint(m:Mission){return 'workspace/'+m.name+'/source/'+m.revision+'/'+m.job;}
  selectSource(select:HTMLSelectElement){
    const name=select.value;
    select.value=this.delivery()?.mission.name||'';
    this.browse(name);
  }
  browse(name:string){
    if(this.busy()||this.edit()!==null)return;
    const m=this.accepted().find(item=>item.name===name);
    if(!m){this.resetSource();return;}
    const project=this.selected()?.name;
    void this.run('Verifying accepted files…',async()=>{
      const data=await this.request()(this.endpoint(m)) as Pick<Delivery,'files'|'changed'>;
      if(this.selected()?.name!==project)return;
      this.resetSource();
      this.delivery.set({...data,mission:m});this.focus.set(m.name);
    });
  }
  inspect(project:Project,index:number){
    const source=this.delivery(), name=this.inventory()[index];
    this.preview.set(null);this.application.set(false);
    void this.run('Reading snapshot…',async()=>{
      const path=source?this.endpoint(source.mission):'workspace/'+project.name+'/files';
      const data=await this.request()(path+'/'+index) as Preview;
      if(this.selected()?.name===project.name&&this.delivery()===source)this.preview.set({...data,name});
    });
  }
  reference(name:string){
    this.message=(this.message.trimEnd()+' '+name+' ').trimStart();
  }
  async copyProject(p:Project,change?:{file:string;text:string}){
    const m=this.delivery()?.mission, message=this.message;
    const project=(change?'edit-':'next-')+crypto.randomUUID().slice(0,8);
    const origin=m?{action:'continue',mission:m.name,revision:m.revision,job:m.job}
      :{action:'edit_file',parent:p.name,base:p.base};
    await this.request()('workspace',{...origin,project,...change});
    await this.load(project,message);
  }
  saveEdit(p:Project,file:string){
    const text=this.edit();
    if(text===null||!text.trim()||this.busy())return;
    if(new TextEncoder().encode(text).length>32768){this.error.set('Limit edits to 32 KiB.');return;}
    void this.run('Saving local copy…',()=>this.copyProject(p,{file,text}));
  }
  assign(name:string){
    this.manual.set(true);
    const empty=this.outputs.findIndex(t=>!t.name&&!t.prompt);
    if(name&&empty>=0)this.outputs[empty]=target(name);
    else this.outputs.push(target(name));
  }
  remove(index:number){
    this.outputs.splice(index,1);
    for(const t of this.outputs){
      t.depends_on=t.depends_on.filter(d=>d!=='task'+(index+1)).map(d=>{
        const n=Number(d.slice(4));
        return n>index+1?'task'+(n-1):d;
      });
    }
  }
  toggle(t:Target,index:number){
    const key='task'+(index+1);
    t.depends_on=t.depends_on.includes(key)?t.depends_on.filter(d=>d!==key):[...t.depends_on,key];
  }
  applyWorkflow(w:Workflow){
    const edited=this.outputs.length>1||this.outputs[0].name||this.outputs[0].prompt||this.live||
      this.outputs[0].role!=='software'||this.outputs[0].check!=='text'||
      this.workers!==1||this.tokens||this.cost||Object.keys(this.models).length;
    if(edited&&!confirm('Replace the current outputs, assignments, routes and worker limit with '+w.label+
        '? The mission ID, title, objective and stricter token and cost thresholds will stay.'))return;
    this.live=false;this.error.set('');this.saved.set('');
    this.workflow={id:w.id,version:w.version};
    this.templateId=w.builtin?'':w.id;
    this.description=w.description;
    this.models={...w.policy.models};
    this.workers=w.policy.workers||1;
    const tighter=(limit:string,proposed?:number)=>!proposed?limit:String(limit?Math.min(+limit,proposed):proposed);
    this.tokens=tighter(this.tokens,w.policy.token_limit);
    this.cost=tighter(this.cost,w.policy.cost_limit_usd);
    this.outputs=w.outputs.map(t=>({...t,suite:t.suite||'',depends_on:[...(t.depends_on||[])]}));
    void this.library()?.preview('');
  }
  assigned(name:string){return this.outputs.some(t=>t.name===name);}
  suites(p:Project){
    return p.files.filter(file=>/(^|\/)test_[a-zA-Z0-9_]+\.py$/.test(file)&&!this.assigned(file));
  }
  routes(){
    return [...new Set([...(this.live?['planner']:[]),...this.outputs.map(t=>t.role),'debug','review'])];
  }
  configuration(){
    const models=Object.fromEntries(this.routes().filter(r=>this.models[r]).map(r=>[r,this.models[r]]));
    const policy:Policy={workers:this.workers,models};
    if(this.tokens)policy.token_limit=Number(this.tokens);
    if(this.cost)policy.cost_limit_usd=Number(this.cost);
    const outputs=this.outputs.map(({suite,...t})=>({...t,prompt:this.live?'':t.prompt.trim(),
      depends_on:this.live?[]:t.depends_on,...(t.check==='unittest'?{suite}:{})}));
    return {outputs,policy};
  }
  saveTemplate(p:Project){
    const id=this.templateId.trim();
    const version=this.workflow?.id===id?this.workflow.version:0;
    if(this.live||!id)return;
    if(!confirm((version?'Save a new revision of '+id+'?':'Save '+id+' as a local workflow?')+
      ' Workspace users will see output paths, suite names, instructions, dependencies and model settings.'))return;
    this.saved.set('');
    void this.run('Saving workflow…',async()=>{
      const ref=await this.request()('workspace',{action:'save_template',id,version,description:this.description.trim(),
        project:p.name,base:p.base,...this.configuration()}) as TemplateRef;
      this.workflow=ref;
      this.saved.set('Saved '+ref.id+' · v'+ref.version);
      await this.library()?.reload();
    });
  }
  plan(p:Project){
    const model=this.models['planner']||this.scope().models[0];
    if(this.live&&!confirm('Send the objective, output names and specialist roles to '+model+' via OpenCode? This can incur charges. File contents stay local during planning. OpenCode replaces offline instructions and dependencies.'))return;
    void this.run(this.live?'Planning with OpenCode…':'Saving draft…',async()=>{
      const name=this.name.trim();
      await this.request()('workspace',{action:'plan',project:p.name,base:p.base,name,title:this.title.trim(),
        goal:this.goal.trim(),mode:this.live?'live':'offline',...this.configuration(),
        ...(this.workflow?{workflow:this.workflow}:{})});
      this.choose(p);
      this.created.emit(name);
    });
  }
}
