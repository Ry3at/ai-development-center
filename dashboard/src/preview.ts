import {Component, computed, input, signal, OnInit} from '@angular/core';
import {WebPreview, Bundle, AppRequest, AppResponse} from './web-preview';

interface DataState {
  version:number; files:{name:string;size:number;sqlite:boolean}[]; pytest:boolean; api:boolean;
  modules:string[]; angular:boolean;
}
interface DatabasePage {
  file:string; tables:string[]; table:string|null; columns:string[]; rows:(string|null)[][];
  offset:number; more:boolean; wide:boolean;
}
interface Result {output:string; code:number; reason:string; seconds:number; data?:DataState;response?:AppResponse}
type Mode='script'|'tests'|'pytest'|'data'|'api'|'web';

@Component({selector:'application-preview',imports:[WebPreview],templateUrl:'./preview.html'})
export class ApplicationPreview implements OnInit {
  mission=input.required<{name:string;revision:number;job:string|null;tasks:{files:string[]}[]}>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  files=computed(()=>this.mission().tasks.flatMap(t=>t.files).filter(f=>f.endsWith('.py')));
  angular=computed(()=>this.data()?.angular);
  bundle=signal<Bundle|null>(null);
  page=signal<DatabasePage|null>(null);
  backend='';
  selected='';
  args='';
  method='GET';
  path='/';
  body='';
  data=signal<DataState|null>(null);
  result=signal<Result|null>(null);
  busy=signal('');
  error=signal('');
  ngOnInit(){void this.refresh();}
  entry(){
    return this.selected||this.files().find(f=>/(^|\/)(main|cli|__main__)\.py$/.test(f))
      ||this.files().find(f=>!f.endsWith('__init__.py'))||this.files()[0];
  }
  suite(){return /(^|\/)test_[a-zA-Z0-9_]+\.py$/.test(this.entry());}
  endpoint(){return 'workspace/'+this.mission().name+'/runtime/'+this.mission().job;}
  clear(){this.error.set('');this.result.set(null);}
  async work(status:string,action:()=>Promise<void>){
    if(this.busy())return;
    this.error.set('');this.busy.set(status);
    try{await action();}catch(e){this.error.set(String(e));}finally{this.busy.set('');}
  }
  async refresh(){
    await this.work('Checking local runtime…',async()=>{
      this.update(await this.request()(this.endpoint()) as DataState);
    });
  }
  update(data:DataState){
    if(data.version!==this.data()?.version)this.page.set(null);
    this.data.set(data);
  }
  inspect(file:string,table:string|null=null,offset=0){
    const m=this.mission();
    void this.work('Reading the saved database…',async()=>{
      const page=await this.request()('workspace',{action:'inspect_data',mission:m.name,revision:m.revision,
        job:m.job,version:this.data()?.version,file,table,offset}) as DatabasePage;
      this.page.set({...page,file});
    });
  }
  launch(){
    const m=this.mission(),backend=this.backend;
    const disclosure=backend?' The app can call '+backend+' and read or replace saved data for this delivery.':' No API is connected.';
    if(!confirm('Run the reviewed Angular code in a sandboxed browser frame?'+disclosure+' Only launch trusted apps and use test data.'))return;
    this.clear();
    void this.work('Compiling the accepted application…',async()=>{
      const code=await this.request()('workspace',{action:'launch_angular',mission:m.name,
        revision:m.revision,job:m.job}) as Bundle;
      this.bundle.set({...code,backend});
    });
  }
  send=async(options:AppRequest):Promise<AppResponse>=>{
    const m=this.mission(),entry=this.bundle()?.backend;
    if(!entry||this.busy())throw Error('Local runtime busy or disconnected');
    this.busy.set('Running local request…');
    try{
      const r=await this.request()('workspace',{action:'run_app',mission:m.name,revision:m.revision,
        job:m.job,entry,mode:'web',version:this.data()?.version,options}) as Result;
      if(r.data)this.update(r.data);
      if(!r.response)throw Error('No local response');
      return r.response;
    }finally{this.busy.set('');}
  };
  save(blob:Blob,suffix:string){
    const link=document.createElement('a');
    link.href=URL.createObjectURL(blob);
    link.download=this.mission().name+suffix;link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  }
  build(){
    if(!confirm('Compile src/main.ts with the local Angular toolchain in isolation? Review the source before opening the downloaded app.'))return;
    const m=this.mission();
    this.clear();
    void this.work('Building the Angular application…',async()=>{
      const blob=await this.request()('workspace',{action:'build_angular',mission:m.name,revision:m.revision,job:m.job}) as Blob;
      this.save(blob,'-angular.zip');
    });
  }
  async download(){
    await this.work('Preparing data archive…',async()=>{
      const blob=await this.request()(this.endpoint()+'/download') as Blob;
      this.save(blob,'-data.zip');
    });
  }
  run(mode:Mode){
    const m=this.mission(),entry=this.entry();
    const scope=mode==='data'||mode==='web'?'This program can read and replace saved data for this delivery.':
      'Saved runtime data is excluded.';
    if(this.busy()||!confirm('Run '+entry+' in an isolated Python sandbox? The program can read the entire project. '+scope+' Review its code first.'))return;
    this.clear();
    void this.work('Verifying delivery and running Python…',async()=>{
      const ref={mission:m.name,revision:m.revision,job:m.job,entry};
      const args=this.args?this.args.split('\n'):[];
      const options=mode==='api'||mode==='web'?{method:this.method,path:this.path,body:this.body.trim()?JSON.parse(this.body):null}:
        mode==='pytest'?[]:args;
      const payload=mode==='script'||mode==='tests'
        ?{...ref,action:'preview_python',args:mode==='tests'?[]:args,tests:mode==='tests'}
        :{...ref,action:'run_app',mode,options,version:this.data()?.version};
      const result=await this.request()('workspace',payload) as Result;
      if(result.data)this.update(result.data);
      if(result.response)result.output='HTTP '+result.response.status+'\n'+result.response.text;
      this.result.set(result);
    });
  }
}
