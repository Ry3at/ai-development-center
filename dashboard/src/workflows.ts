import {Component, input, output, signal, computed, OnInit} from '@angular/core';
import {Policy} from './management';

export interface TemplateRef {id:string;version:number}
interface Entry extends TemplateRef {label:string;builtin:boolean}
export interface Workflow extends Entry {
  description:string;policy:Policy;
  outputs:{name:string;role:string;check:string;suite?:string;prompt:string;depends_on?:string[]}[];
}

function suggest(goal:string, files:string[]){
  const text=goal.toLowerCase();
  if(/\b(model|ai|ml|classifier|training|train|neural|prediction|dataset split)\b/.test(text))return 'ai';
  if(/\b(regression|qa|test suite|tests|coverage|quality assurance)\b/.test(text))return 'qa';
  if(/\b(documentation|document|guide|manual|handbook|tutorial|readme)\b/.test(text))return 'documentation';
  if(/\b(analysis|analyze|analyse|statistics|csv|trends|dataset)\b/.test(text))return 'analysis';
  if(/\b(software|api|implement|feature|application|code|function)\b/.test(text))return 'software';
  if(files.some(f=>/\.(csv|tsv|jsonl)$/i.test(f)))return 'analysis';
  if(files.length&&files.every(f=>/\.(txt|md|rst)$/i.test(f)))return 'documentation';
  return 'software';
}

@Component({selector:'workflow-library',templateUrl:'./workflows.html'})
export class WorkflowLibrary implements OnInit {
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  files=input.required<string[]>();
  goal=input.required<string>();
  models=input.required<string[]>();
  apply=output<Workflow>();
  entries=signal<Entry[]>([]);
  current=signal<Workflow|null>(null);
  loading=signal(false);
  error=signal('');
  version=1;
  recommended=computed(()=>this.entries().find(e=>e.id===suggest(this.goal(),this.files())));
  latest=computed(()=>this.entries().find(e=>e.id===this.current()?.id)?.version||1);
  unavailable=computed(()=>Object.values(this.current()?.policy.models||{}).filter(m=>!this.models().includes(m)));
  missing=computed(()=>this.current()?.outputs.filter(t=>t.suite&&!this.files().includes(t.suite)).map(t=>t.suite)||[]);
  readonly pairs=Object.entries;
  private sequence=0;
  ngOnInit(){void this.reload();}
  async reload(){
    const seq=++this.sequence;
    this.loading.set(true);this.error.set('');this.current.set(null);
    try{
      const data=await this.request()('workspace/templates') as Entry[];
      if(seq===this.sequence)this.entries.set(data);
    }catch(e){if(seq===this.sequence)this.error.set(String(e));}
    finally{if(seq===this.sequence)this.loading.set(false);}
  }
  async preview(id:string,version?:number){
    const seq=++this.sequence;
    const entry=this.entries().find(e=>e.id===id);
    this.error.set('');this.current.set(null);
    this.loading.set(!!entry);
    if(!entry)return;
    const n=version??entry.version;
    try{
      const data=await this.request()('workspace/templates/'+entry.id+'/revisions/'+n) as Workflow;
      if(seq===this.sequence){this.version=data.version;this.current.set(data);}
    }catch(e){if(seq===this.sequence)this.error.set(String(e));}
    finally{if(seq===this.sequence)this.loading.set(false);}
  }
  use(w:Workflow){
    this.apply.emit(w);
  }
}
