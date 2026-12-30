import {Component,computed,input,output,signal} from '@angular/core';

interface Entry {
  path:string; language:string; problem?:string; truncated:boolean;
  symbols:{kind:string;name:string;line:number|null}[];
  imports:string[]; used_by:string[]; tests:string[];
  outline?:string; digest?:string;
}
interface Catalog {base:string;files:Entry[]}

function words(text:string){
  return new Set(text.replace(/(\p{Ll})(\p{Lu})/gu,'$1 $2').toLowerCase().match(/[\p{L}\p{N}]{3,}/gu)||[]);
}

@Component({selector:'project-code-map',templateUrl:'./code-map.html'})
export class ProjectCodeMap {
  project=input.required<{name:string;base:string}>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  busy=input.required<boolean>();
  query=input.required<string>();
  inspect=output<string>();
  entries=signal<Entry[]>([]);
  loading=signal(false);
  error=signal('');
  filter=signal('');
  focus=signal('');
  picked=signal<Entry[]>([]);
  bytes=computed(()=>this.picked().length?
    new TextEncoder().encode(JSON.stringify(this.picked().map(f=>f.outline))).length:0);
  overLimit=computed(()=>this.bytes()>8192);
  visible=computed(()=>{
    const term=this.filter().trim().toLowerCase(), query=words(this.query());
    return this.entries().flatMap(file=>{
      const labels=[file.path,...file.symbols.map(s=>s.name)];
      if(!labels.some(label=>label.toLowerCase().includes(term)))return [];
      const matches=[...words(labels.join(' '))].filter(word=>query.has(word));
      return [{file,matches}];
    }).sort((a,b)=>b.matches.length-a.matches.length);
  });
  active=computed(()=>this.visible().find(row=>row.file.path===this.focus())?.file||this.visible()[0]?.file);
  async load(){
    if(this.loading()||this.entries().length)return;
    this.loading.set(true);this.error.set('');
    try{
      const p=this.project(), data=await this.request()('workspace/'+p.name+'/map') as Catalog;
      if(data.base!==p.base)throw Error('Project changed. Reload the workspace.');
      this.entries.set(data.files);
    }catch(e){this.error.set(String(e));}
    finally{this.loading.set(false);}
  }
  show(path:string){
    this.filter.set('');
    this.focus.set(path);
  }
  clear(){this.picked.set([]);}
  pick(file:Entry){
    this.picked.update(all=>all.includes(file)?all.filter(f=>f!==file):[...all,file]);
  }
}
