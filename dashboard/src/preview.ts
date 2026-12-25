import {Component, computed, input, signal} from '@angular/core';

interface Result {output:string; code:number; reason:string; seconds:number}

@Component({selector:'application-preview',templateUrl:'./preview.html'})
export class ApplicationPreview {
  mission=input.required<{name:string;revision:number;job:string|null;tasks:{files:string[]}[]}>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  files=computed(()=>this.mission().tasks.flatMap(t=>t.files).filter(f=>f.endsWith('.py')));
  selected='';
  args='';
  result=signal<Result|null>(null);
  busy=signal(false);
  error=signal('');
  entry(){return this.selected||this.files().find(f=>/(^|\/)main\.py$/.test(f))||this.files()[0];}
  suite(){return /(^|\/)test_[a-zA-Z0-9_]+\.py$/.test(this.entry());}
  clear(){this.error.set('');this.result.set(null);}
  async run(tests:boolean){
    const m=this.mission(),entry=this.entry();
    if(this.busy()||!confirm('Run '+entry+' in a temporary read-only Python sandbox? The program can read all project files. Review its code first.'))return;
    this.clear();this.busy.set(true);
    try{
      this.result.set(await this.request()('workspace',{action:'preview_python',mission:m.name,revision:m.revision,
        job:m.job,entry,tests,args:tests||!this.args?[]:this.args.split('\n')}) as Result);
    }catch(e){this.error.set(String(e));}finally{this.busy.set(false);}
  }
}
