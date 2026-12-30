import {ApplicationPreview} from './preview';
import {ProjectWorkspace} from './workspace';
import {OperationsPanel} from './operations';
import {MissionManager, Policy, Scope, Change, Loop} from './management';
import {PlanEditor} from './editor';
import {Component, signal, computed, OnDestroy, viewChild} from '@angular/core';
import {TaskGraph, Task} from './graph';
import {bootstrapApplication} from '@angular/platform-browser';

interface Job {
  id:string; title:string; state:string; mode:string; created:number;
  elapsed:number; passed:number; total:number; tries:number;
}
interface Usage {
  steps:number; input:number; output:number; reasoning:number;
  cache_read:number; cache_write:number; cost:number|null;
}
interface Resources {
  configured:number; slots:number; cpu:number; available:number; disk:number; token_limit:number|null;
}
interface TestResult {total:number;problems:number;skipped:number;passed:boolean}
interface Attempt {
  behavior?:{kind:string;step:number;total:number;passed:number;status:string}[];
  last_activity?:number|null; tests?:TestResult[]; model?:string; role?:string|null; usage:Usage|null;
  task:string; n:number; start:number; end:number|null; reason:string|null; event_count:number; hint:string;
}
interface Entry {seq:number; ts:number; task:string|null; state:string; note:string}
interface Patch {text:string; truncated:boolean}
interface Detail extends Job {
  loop?:Loop;
  idle_seconds?:number;
  integration?:TestResult[];
  base:string; model:string; usage:Usage; attempts:Attempt[]; events:Entry[];
  registration:string|null; hold?:string; policy?:Policy; budget:number; tasks:Task[]; patch?:Patch;
}
interface Plan {
  id:string; name:string; title:string; base:string; model:string; attempts:number;
  checks:number; isolated:boolean; enabled:boolean; tasks:Task[];
}
interface Mission {
  model:string; policy:Policy; lesson_count:number;
  name:string; title:string; state:string; revision:number; job:string|null; tasks:Task[];
}
interface Board {jobs:Job[]; version:string; generated:number; details?:Record<string, Detail>}

@Component({imports:[ApplicationPreview,ProjectWorkspace,OperationsPanel,TaskGraph,PlanEditor,MissionManager],selector:'aidc-app', templateUrl:'./main.html'})
class Panel implements OnDestroy {
  readonly offline = !!document.getElementById('snapshot');
  readonly token = location.hash.slice(1);
  data = signal<Board>({jobs:[],version:'',generated:0});
  resources = signal<Resources|null>(null);
  streaming = signal(false);
  private stream?:AbortController;
  scope = signal<Scope|null>(null);
  manageApi = (path:string,body?:object,key='')=>this.api(path,!!body,key,body);
  missions = signal<Mission[]>([]);
  showWorkspace = signal(false);
  workspace = viewChild(ProjectWorkspace);
  roadmapResult=signal<Change|null>(null);
  showOperations = signal(false);
  showMissions = signal(false);
  missionName = signal('');
  mission = computed(()=>this.missions().find(m=>m.name===this.missionName())||this.missions()[0]);
  routes = computed(()=>Object.entries(this.mission()?.policy.models||{}));
  plans = signal<Plan[]>([]);
  showPlans = signal(false);
  editing = signal(false);
  roles = signal<Record<string,string>>({});
  planId = signal('');
  plan = computed(()=>this.plans().find(p=>p.id===this.planId())||this.plans().find(p=>p.enabled)||this.plans()[0]);
  managedJob = computed(()=>this.missions().find(m=>m.job===this.detail()?.id &&
    this.scope()?.members[m.name]===m.revision));
  canControl = computed(()=>!!this.managedJob()||this.plans().some(p=>p.enabled && p.id===this.detail()?.registration));
  selected = signal('');
  detail = signal<Detail|null>(null);
  query = signal('');
  filter = signal('All');
  tab = signal('Timeline');
  error = signal('');
  busy = signal(false);
  patch = signal<Patch|null>(null);
  filters = ['All','Active','Queued','Repair pending','Passed','Failed','Interrupted','Cancelled'];
  active = (j:Job)=>['PENDING','RUNNING','VERIFYING'].includes(j.state);
  working = computed(()=>{
    const d=this.detail();
    if(!d||!this.active(d)||d.mode==='demo')return [];
    return d.attempts.filter(a=>!a.end).map(a=>{
      const task=d.tasks.find(t=>t.id===a.task);
      const quiet=a.last_activity?Math.max(0,Math.floor(this.data().generated-a.last_activity)):null;
      return {id:a.task,role:a.role,files:task?.files.join(', '),n:a.n,events:a.event_count,quiet,
        verifying:task?.state==='VERIFYING'||a.role==='gate',
        waiting:!!d.idle_seconds&&quiet!==null&&quiet>=d.idle_seconds*.75};
    });
  });
  loopPhase(d:Detail){
    if(d.state==='VERIFYING')return 'Checking the combined patch';
    const roles=this.working().map(w=>w.role);
    if(roles.includes('review'))return 'Independent review in progress';
    if(roles.includes('gate'))return d.loop?.history.length?'Rechecking the complete application':'Checking application behavior';
    if(roles.includes('debug'))return 'Debugger working on assigned files';
    return 'Implementing the approved plan';
  }
  loopFailure(d:Detail){
    const note=d.events.at(-1)?.note;
    if(note==='TOKEN_LIMIT')return 'Token threshold reached.';
    if(note==='COST_LIMIT')return 'Cost threshold reached.';
    if(note==='TIME_LIMIT')return 'Active time exhausted.';
    if(note==='METER_UNAVAILABLE')return 'Required model usage data was missing.';
    if(d.state==='CANCELLED')return 'Job cancelled.';
    return d.attempts.at(-1)?.hint||'Execution stopped without a verified result.';
  }
  counts = computed(()=>{
    const jobs=this.data().jobs;
    return [
      {name:'All',value:jobs.length,label:'Total runs'},
      {name:'Active',value:jobs.filter(this.active).length,label:'In progress'},
      {name:'Queued',value:jobs.filter(j=>j.state==='QUEUED').length,label:'Waiting'},
      {name:'Passed',value:jobs.filter(j=>j.state==='PASSED').length,label:'Passed'},
      {name:'Failed',value:jobs.filter(j=>j.state==='FAILED').length,label:'Failed'}
    ];
  });
  waiting = computed(()=>this.data().jobs.some(j=>j.state==='QUEUED' && j.mode==='demo'));
  visible = computed(()=>this.data().jobs.filter(j=>{
    const f=this.filter();
    return (f==='All'||(f==='Active'?this.active(j):f.toUpperCase().replace(' ','_')===j.state)) &&
      (j.title+' '+j.id+' '+j.mode).toLowerCase().includes(this.query().trim().toLowerCase());
  }));
  private timer?:number;
  private loading=false;
  private request=0;
  private pendingKeys = new Map<string,string>();

  private sessionChanged=()=>{
    // A replacement session URL may differ only by its private fragment.
    if(location.hash.length>1)location.reload();
  };
  constructor() {
    if(this.offline) {
      this.data.set(JSON.parse(document.getElementById('snapshot')!.textContent!));
      this.match();
    } else {
      window.addEventListener('hashchange',this.sessionChanged);
      history.replaceState(null,'',location.pathname);
      if(!this.token){this.error.set('Open the private URL printed by ./local dashboard.');return;}
      void this.api<Record<string,string>>('agents').then(r=>this.roles.set(r)).catch(e=>this.error.set(String(e)));
      void this.api<Scope|null>('management').then(scope=>{
        this.scope.set(scope);
        if(scope?.workspace)this.showWorkspace.set(true);
        else if(scope){this.missionName.set(scope.root);this.showMissions.set(true);}
      }).catch(e=>this.error.set(String(e)));
      void this.refresh();
      this.timer=window.setInterval(()=>void this.refresh(),2000);
    }
  }
  ngOnDestroy(){
    window.removeEventListener('hashchange',this.sessionChanged);
    window.clearInterval(this.timer);this.stream?.abort();
  }
  // Use fetch so the bearer token never enters the URL. The detail endpoint
  // remains the source of truth for both stream notifications and recovery.
  async watch(id:string,cursor:number){
    const stream=this.stream=new AbortController();
    try {
      const r=await fetch('/v1/jobs/'+id+'/events?after='+cursor,{
        headers:{Authorization:'Bearer '+this.token},signal:stream.signal,cache:'no-store'
      });
      if(!r.ok||!r.body||stream.signal.aborted)return;
      const reader=r.body.pipeThrough(new TextDecoderStream()).getReader();
      this.streaming.set(true);
      let buffer='';
      while(!stream.signal.aborted){
        const {done,value}=await reader.read();
        if(done||stream.signal.aborted)break;
        const frames=(buffer+value).split('\n\n');
        buffer=frames.pop()!;
        if(frames.some(f=>f.startsWith('id:')))await this.select(id);
      }
    } catch { /* Reconnect on the next poll using the last applied sequence. */ }
    finally {
      if(this.stream===stream){this.stream=undefined;this.streaming.set(false);}
    }
  }
  async api<T>(path:string, post=false, key='', body?:object):Promise<T> {
    const headers:Record<string,string>={Authorization:'Bearer '+this.token};
    if(key) headers['Idempotency-Key']=key;
    if(body)headers['Content-Type']='application/json';
    const r=await fetch('/v1/'+path,{method:post?'POST':'GET',headers,cache:'no-store',
      body:body?JSON.stringify(body):undefined,signal:body?undefined:AbortSignal.timeout(35000)});
    if(!r.ok) {
      if(r.status===401) throw Error('Open the private URL from the current dashboard session.');
      throw Error((await r.json().catch(()=>({}))).detail || 'Request failed ('+r.status+')');
    }
    if(r.headers.get('content-type')==='application/zip')return await r.blob() as T;
    return r.json();
  }
  async refresh(){
    if(this.loading||this.offline) return;
    this.loading=true;
    try {
      const [board,plans,resources,missions]=await Promise.all([
        this.api<Board>('jobs'),this.api<Plan[]>('projects'),this.api<Resources>('resources'),
        this.api<Mission[]>('missions')]);
      this.missions.set(missions);
      this.resources.set(resources);
      this.data.set(board);
      this.plans.set(plans);
      await this.match();
    } catch(e){this.error.set(String(e));}
    finally {this.loading=false;}
  }
  match(){
    const items=this.visible();
    return this.select(items.find(j=>j.id===this.selected())?.id||items[0]?.id||'');
  }
  async select(id:string){
    const req=++this.request;
    if(id!==this.selected()){
      this.stream?.abort();this.stream=undefined;this.streaming.set(false);
      this.selected.set(id); this.detail.set(null); this.patch.set(null); this.tab.set('Timeline');
    }
    if(!id) return;
    try {
      const old=this.detail()?.events||[];
      const cursor=old.at(-1)?.seq||0;
      const d=this.offline?this.data().details![id]:await this.api<Detail>('jobs/'+id+'?after='+cursor);
      if(req!==this.request) return;
      if(!this.offline) d.events=[...old,...d.events];
      this.detail.set(d);
      if(!this.offline && !this.stream && (this.active(d)||d.state==='QUEUED'))
        void this.watch(id,d.events.at(-1)?.seq||0);
      if(this.tab()==='Patch' && !this.patch()) await this.open('Patch');
    } catch(e){this.error.set(String(e));}
  }
  async managed(change:Change){
    this.error.set('');
    if(change.roadmap)this.roadmapResult.set(change);
    try{
      this.scope.set(await this.api<Scope>('management'));
      this.missionName.set(change.name);
      await this.refresh();
      if(['approve','approve_repairs'].includes(change.action)&&change.job)this.openMissionJob(change.job);
    }catch(e){this.error.set(String(e));}
  }
  async returnToRoadmap(project:string){
    const workspace=this.workspace();
    if(!workspace||workspace.busy()||workspace.editing())return;
    this.showMissions.set(false);
    this.showWorkspace.set(true);
    await workspace.openRoadmap(project);
    window.scrollTo({top:0});
  }
  async workspaceCreated(name:string,open=true){
    try{
      const [scope,missions]=await Promise.all([this.api<Scope>('management'),this.api<Mission[]>('missions')]);
      this.scope.set(scope);this.missions.set(missions);
      if(open)this.showManaged(name);
    }catch(e){this.error.set(String(e));}
  }
  nextProject(m:Mission,message:string){
    void this.followUp(m,'next-'+crypto.randomUUID().slice(0,8),message);
  }
  async followUp(m:Mission,project:string,message=''){
    const current=this.workspace();
    if(this.busy()||current?.busy())return;
    if(current?.editing()&&!confirm('Discard all open workspace edits and start a follow-up?'))return;
    this.busy.set(true);this.error.set('');
    try{
      await this.manageApi('workspace',{action:'continue',mission:m.name,revision:m.revision,job:m.job,project});
      await current?.load(project,message.trim());
      this.showMissions.set(false);
      this.showWorkspace.set(true);
      window.scrollTo({top:0});
    }catch(e){this.error.set(String(e));window.scrollTo({top:0});}
    finally{this.busy.set(false);}
  }
  testSummary(t:TestResult){
    return (t.passed?'Passed':'Failed')+' · '+t.total+' tests run · '+t.problems+' problems · '+t.skipped+' skipped';
  }
  async download(name:string){
    this.busy.set(true);this.error.set('');
    try{
      const zip=await this.api<Blob>('workspace/'+name+'/delivery');
      const a=document.createElement('a');
      a.href=URL.createObjectURL(zip);a.download=name+'.zip';a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),30000);
    }catch(e){this.error.set(String(e));}
    finally{this.busy.set(false);}
  }
  showManaged(name:string){
    this.showWorkspace.set(false);
    this.showOperations.set(false);
    this.missionName.set(name);
    this.showMissions.set(true);
    window.scrollTo({top:0});
  }
  openMissionJob(id:string){
    this.showWorkspace.set(false);
    this.showOperations.set(false);
    this.showMissions.set(false);
    this.filter.set('All');
    this.query.set('');
    void this.select(id);
  }
  setFilter(f:string){this.filter.set(f); void this.match();}
  search(q:string){this.query.set(q); void this.match();}
  async open(tab:string){
    this.tab.set(tab);
    const d=this.detail();
    if(tab!=='Patch'||!d||d.state!=='PASSED'||this.patch())return;
    try{
      const p=this.offline?d.patch:await this.api<Patch>('jobs/'+d.id+'/patch');
      if(d.id===this.selected())this.patch.set(p||null);
    }catch(e){this.error.set(String(e));}
  }
  async command(path:string){
    if(this.offline || this.busy()) return;
    const queuePlan=path.startsWith('projects/');
    const submitting=path==='jobs'||queuePlan;
    const d=this.detail();
    if(queuePlan) {
      const plan=this.plan();
      if(!plan?.enabled || !confirm('Queue '+plan.name+' at '+plan.base.slice(0,12)+' for '+plan.model+'? A live batch can dispatch this job.')) return;
    } else if(path.endsWith('/start')||path.endsWith('/resume')) {
      if(!d || !this.canControl() || !confirm((path.endsWith('/resume')?'Resume':'Start')+' live job '+d.id+' at '+d.base.slice(0,12)+
          '? '+[...new Set([d.model,...Object.values(d.policy?.models||{})])].join(', ')+
          ' may receive project content and incur charges. Up to '+d.budget+' attempts per task.'))return;
    } else if(path.includes('/') && !confirm('Confirm '+path.split('/').pop()+' for '+this.selected()+'?'))return;
    this.busy.set(true); this.error.set('');
    try {
      if(submitting&&!this.pendingKeys.has(path)) this.pendingKeys.set(path,crypto.randomUUID());
      const r=await this.api<{id?:string}>(path,true,this.pendingKeys.get(path));
      if(submitting){
        this.pendingKeys.delete(path);this.showPlans.set(false);
        this.filter.set('All');this.query.set('');await this.select(r.id!);
      }
      await this.refresh();
    }catch(e){this.error.set(String(e));}
    finally{this.busy.set(false);}
  }
  stamp(ts:number){return new Date(ts*1000).toISOString().slice(5,19).replace('T','  ');}
  clock(ts:number){return new Date(ts*1000).toISOString().slice(11,23);}
  pretty(s:string){return s.slice(0,1)+s.slice(1).toLowerCase().replaceAll('_',' ');}
  end(a:Attempt){return a.end||this.data().generated;}
  start(d:Detail){return d.attempts[0]?.start||d.created;}
  span(d:Detail){return Math.max(.001,...d.attempts.map(a=>this.end(a)-this.start(d)));}
  lineClass(line:string){return line.startsWith('+')?'plus':line.startsWith('-')?'minus':line.startsWith('@@')?'hunk':'';}
}
bootstrapApplication(Panel).catch(e=>{document.querySelector('aidc-app')!.textContent='Dashboard could not start.';console.error(e);});
