import {Component, computed, ElementRef, input, OnInit, signal, viewChild} from '@angular/core';

interface Note {id:number;version:number;kind:string;text:string;inherited:string|null}
interface Origin {project:string;parent:string;mission?:string;revision?:number;title?:string;targets?:string[];edited?:string}
interface Catalog {notes:Note[];history:Origin[]}

@Component({selector:'project-memory',templateUrl:'./memory.html'})
export class ProjectMemory implements OnInit {
  project=input.required<{name:string;base:string}>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  busy=input.required<boolean>();
  query=input.required<string>();
  panel=viewChild.required<ElementRef<HTMLDetailsElement>>('panel');
  kinds=['Goal','Decision','Convention','Issue','Implementation'];
  data=signal<Catalog>({notes:[],history:[]});
  loading=signal(false);
  error=signal('');
  filter=signal('');
  category=signal('');
  picked=signal<Note[]>([]);
  bytes=computed(()=>{
    const notes=this.picked().map(({id,version,kind,text})=>({id,version,text:kind+' · '+text}));
    return notes.length?new TextEncoder().encode(JSON.stringify(notes)).length:0;
  });
  overLimit=computed(()=>this.bytes()>8192);
  editing=signal<Note|null>(null);
  kind='Decision';
  text=signal('');
  visible=computed(()=>{
    const term=this.filter().trim().toLowerCase(), category=this.category();
    const words=new Set(this.query().toLowerCase().match(/[\p{L}\p{N}_]{3,}/gu)||[]);
    return this.data().notes.filter(n=>(!category||n.kind===category)&&n.text.toLowerCase().includes(term))
      .map(note=>{
        const matches=new Set(note.text.toLowerCase().match(/[\p{L}\p{N}_]{3,}/gu)||[]);
        return {note,score:[...matches].filter(word=>words.has(word)).length};
      }).sort((a,b)=>b.score-a.score);
  });
  ngOnInit(){void this.load();}
  async load(body?:object){
    if(this.loading())return;
    this.loading.set(true);this.error.set('');
    try{
      const p=this.project();
      const catalog=await this.request()(body?'workspace':'workspace/'+p.name+'/memory',
        body?{...body,project:p.name,base:p.base}:undefined) as Catalog;
      this.data.set(catalog);
      this.clear();
      if(body){this.reset();this.filter.set('');this.category.set('');}
    }catch(e){this.error.set(String(e));}
    finally{this.loading.set(false);}
  }
  clear(){this.picked.set([]);}
  pick(n:Note){
    this.picked.update(all=>all.includes(n)?all.filter(item=>item!==n):[...all,n]);
  }
  reset(){this.editing.set(null);this.kind='Decision';this.text.set('');}
  fill(text:string,kind:string,n:Note|null=null){
    if(this.text().trim()&&!confirm('Replace the unsaved note text?'))return;
    this.editing.set(n);this.text.set(text);this.kind=kind;
    const panel=this.panel().nativeElement;
    panel.open=true;panel.scrollIntoView({block:'nearest'});
  }
  save(){
    const n=this.editing();
    const action=n?{action:'edit_note',id:n.id,version:n.version}:{action:'add_note'};
    void this.load({...action,text:this.text(),kind:this.kind});
  }
  remove(n:Note){
    if(confirm('Delete this note from '+this.project().name+'? Copies in other projects and existing mission snapshots remain.'))
      void this.load({action:'delete_note',id:n.id,version:n.version});
  }
  summary(item:Origin){
    return [item.title?item.title+' · '+item.mission+' r'+item.revision:'',
      item.targets?.length?'Planned files · '+item.targets.join(', '):'',
      item.edited?'Local changes · '+item.edited:''].filter(Boolean).join('\n');
  }
}
