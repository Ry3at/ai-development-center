import {Component, computed, input, signal} from '@angular/core';
import {Task, TaskGraph} from './graph';

interface DraftTask {
  id:string; role?:string; prompt:string; files:string; depends:string[]; checks:string;
}
const blank = (id:string):DraftTask=>({id,prompt:'',files:'',depends:[],checks:''});
const identifier=/^[a-z][a-z0-9_-]{0,39}$/;
const printable=(s:string)=>!/[\p{C}\p{Zl}\p{Zp}]/u.test(s);
const readOnly=(role?:string)=>role==='gate'||role==='review';
const paths=(t:DraftTask)=>t.files.split('\n').filter(Boolean);

function commands(text:string):string[][]|null {
  try {
    const rows=JSON.parse(text);
    if(Array.isArray(rows)&&rows.length>=1&&rows.length<=12&&rows.every(row=>
      Array.isArray(row)&&row.length>=1&&row.length<=64&&row.every(arg=>
        typeof arg==='string'&&arg.length>0&&arg.length<=2048&&!arg.includes('\0'))))return rows;
  }catch{}
  return null;
}

function graph(tasks:DraftTask[]):Task[] {
  const levels=new Map<string,number>();
  for(const t of tasks){
    if(!identifier.test(t.id)||tasks.filter(other=>other.id===t.id).length!==1)
      throw Error('Use unique lowercase task IDs starting with a letter, up to 40 characters.');
    if(new Set(t.depends).size!==t.depends.length)throw Error('Repeated prerequisite in '+t.id);
  }
  while(levels.size<tasks.length) {
    const ready=tasks.filter(t=>!levels.has(t.id)&&t.depends.every(parent=>levels.has(parent)));
    if(!ready.length)throw Error('Unknown prerequisite or dependency cycle.');
    for(const t of ready)levels.set(t.id,Math.max(-1,...t.depends.map(parent=>levels.get(parent)!))+1);
  }
  return tasks.map(t=>({id:t.id,role:t.role,level:levels.get(t.id)!,files:paths(t),depends:t.depends,
    state:'DRAFT',tries:0,checks:commands(t.checks)?.length||0}));
}

function validate(title:string,tasks:DraftTask[],integration:string):string {
  if(!title.trim()||title.length>150||!printable(title))return 'Enter a plan title of up to 150 characters.';
  const owned=new Set<string>();
  for(const t of tasks){
    if(!t.prompt.trim()||t.prompt.length>16000||t.prompt.includes('\0'))return t.id+' needs a prompt of up to 16,000 characters.';
    const files=paths(t);
    if(readOnly(t.role)){
      if(!t.depends.length||files.length)return t.id+' needs prerequisites and no editable files.';
    }else if(!files.length||files.length>64)return t.id+' needs 1–64 target files.';
    for(const file of files){
      const parts=file.split('/');
      if(file.length>256||!printable(file)||file.includes('\\')||parts.some(part=>
        !part||part==='.'||part==='..'||/^\.git$|^\.env/i.test(part)))return 'Unsafe file path in '+t.id;
      if(owned.has(file))return 'Duplicate file ownership for '+file;
      owned.add(file);
    }
    if(!commands(t.checks))return 'Enter checks for '+t.id+' as a JSON array of argument arrays.';
  }
  for(const file of owned){
    let parent=file;
    while(parent.includes('/')){
      parent=parent.slice(0,parent.lastIndexOf('/'));
      if(owned.has(parent))return parent+' cannot be both a file and directory.';
    }
  }
  return commands(integration)?'':'Enter integration checks as a JSON array of argument arrays.';
}

@Component({selector:'plan-editor',imports:[TaskGraph],templateUrl:'./editor.html'})
export class PlanEditor {
  roles=input.required<Record<string,string>>();
  options=computed(()=>Object.keys(this.roles()));
  readOnly=readOnly;
  title=signal('Untitled plan');
  tasks=signal([blank('task_1')]);
  focus=signal('task_1');
  integration=signal('');
  message=signal('');
  dirty=signal(false);
  current=computed(()=>this.tasks().find(t=>t.id===this.focus())!);
  nodes=computed(()=>graph(this.tasks()));
  problem=computed(()=>validate(this.title(),this.tasks(),this.integration()));
  // Descendants cannot become prerequisites of the selected node.
  blocked=computed(()=>{
    const ids=new Set([this.focus()]);
    for(const t of this.nodes().slice().sort((a,b)=>a.level-b.level)){
      if(t.depends.some(p=>ids.has(p)))ids.add(t.id);
    }
    return ids;
  });

  changed(){this.dirty.set(true);this.message.set('');}
  update(fields:Partial<DraftTask>){
    this.tasks.update(tasks=>tasks.map(t=>t.id===this.focus()?{...t,...fields}:t));
    this.changed();
  }
  rename(input:HTMLInputElement){
    const id=input.value,old=this.focus();
    if(id===old)return;
    if(!identifier.test(id)||this.tasks().some(t=>t.id===id)){
      this.message.set('Choose a unique lowercase ID starting with a letter. Use letters, digits, hyphens or underscores.');
      input.value=old;
      return;
    }
    this.tasks.update(tasks=>tasks.map(t=>({...t,id:t.id===old?id:t.id,
      depends:t.depends.map(d=>d===old?id:d)})));
    this.focus.set(id);
    this.changed();
  }
  toggle(id:string){
    if(this.blocked().has(id))return;
    const deps=this.current().depends;
    const selected=new Set(deps);
    if(selected.has(id))selected.delete(id);
    else selected.add(id);
    this.update({depends:this.tasks().map(t=>t.id).filter(key=>selected.has(key))});
  }
  add(){
    let i=1;
    while(this.tasks().some(t=>t.id==='task_'+i))i++;
    const task=blank('task_'+i);
    this.tasks.update(tasks=>[...tasks,task]);
    this.focus.set(task.id);
    this.changed();
  }
  remove(){
    const id=this.focus();
    if(!confirm('Remove '+id+' and its dependency links from this draft?'))return;
    this.tasks.update(tasks=>tasks.filter(t=>t.id!==id).map(t=>({...t,depends:t.depends.filter(p=>p!==id)})));
    this.focus.set(this.tasks()[0].id);
    this.changed();
  }
  async load(input:HTMLInputElement){
    const file=input.files?.[0];
    input.value='';
    if(!file)return;
    try{
      if(file.size>4194304)throw Error('Choose a manifest smaller than 4 MiB.');
      let data;
      try{data=JSON.parse(await file.text());}catch{throw Error('Could not read JSON.');}
      const exact=(obj:unknown,keys:string):obj is Record<string,unknown>=>!!obj&&typeof obj==='object'&&
        JSON.stringify(Object.keys(obj).sort())===JSON.stringify(keys.split(' '));
      const strings=(a:unknown):a is string[]=>Array.isArray(a)&&a.every(s=>typeof s==='string');
      if(!exact(data,'checks tasks title')||typeof data.title!=='string'||!Array.isArray(data.tasks)||
        !data.tasks.length||data.tasks.length>32)throw Error('Choose an AIDC manifest with 1–32 tasks.');
      const tasks:DraftTask[]=data.tasks.map((t:unknown)=>{
        if(!(exact(t,'checks depends_on files id prompt')||exact(t,'checks depends_on files id prompt role'))||
           ('role' in t && (typeof t.role!=='string'||!this.options().includes(t.role)))||typeof t.id!=='string'||typeof t.prompt!=='string'||
           !strings(t.depends_on)||!strings(t.files)||t.files.some(f=>!f||!printable(f)))
          throw Error('Invalid task structure.');
        return {id:t.id,role:t.role as string|undefined,prompt:t.prompt,files:t.files.join('\n'),depends:t.depends_on,checks:JSON.stringify(t.checks)};
      });
      graph(tasks);
      if(this.dirty()&&!confirm('Replace the current draft and discard unsaved changes?'))return;
      this.tasks.set(tasks);
      this.focus.set(tasks[0].id);
      this.title.set(data.title);
      this.integration.set(JSON.stringify(data.checks));
      this.dirty.set(false);
      this.message.set('');
    }catch(error){this.message.set(String(error));}
  }
  download(){
    if(this.problem())return;
    const spec={title:this.title(),checks:commands(this.integration()),tasks:this.tasks().map(t=>({
      id:t.id,role:t.role,prompt:t.prompt,files:paths(t),depends_on:t.depends,checks:commands(t.checks)
    }))};
    const url=URL.createObjectURL(new Blob([JSON.stringify(spec,null,2)+'\n'],{type:'application/json'}));
    const a=document.createElement('a');
    a.href=url;
    a.download='aidc-plan.json';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
    this.dirty.set(false);
  }
}
