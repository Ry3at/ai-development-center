import {Component, computed, input, OnChanges, output, signal} from '@angular/core';

interface Item {milestone:string;request:string}
interface TaskRef {mission:string;revision:number;job:string|null}
interface Board {
  version:number; mode:string; pending:Item[];
  completed:(Item&TaskRef&{project:string})[];
  active:(TaskRef&{state:string})|null; successor:string|null;
}

@Component({selector:'project-roadmap',templateUrl:'./roadmap.html'})
export class ProjectRoadmap implements OnChanges {
  project=input.required<{name:string;base:string}>();
  model=input.required<string>();
  active=input.required<boolean>();
  busy=input.required<boolean>();
  request=input.required<(path:string,body?:object)=>Promise<unknown>>();
  prepare=output<string>();
  navigate=output<string>();
  inspect=output<string>();
  data=signal<Board|null>(null);
  loading=signal(false);
  error=signal('');
  linked=signal<number|undefined>(undefined);
  editing=signal(false);
  goal='';
  mode='step';
  items:Item[]=[];
  count=computed(()=>{
    const b=this.data();
    return b?b.completed.length+Number(b.active?.state==='ACCEPTED'):0;
  });
  total=computed(()=>{const b=this.data();return b?b.completed.length+b.pending.length:0;});
  ngOnChanges(){
    if(this.active()&&!this.busy()&&!this.editing()&&!this.linked())void this.load();
  }
  async load(body?:{action:string;[key:string]:unknown}){
    if(this.loading())return;
    const p=this.project();
    this.loading.set(true);this.error.set('');
    try{
      const answer=await this.request()(body?'workspace':'workspace/'+p.name+'/roadmap',
        body?{...body,project:p.name,base:p.base,version:this.data()!.version}:undefined);
      if(body?.action==='propose_roadmap'){
        this.items=(answer as {items:Item[]}).items;
      }else if(body?.action==='advance_roadmap'){
        this.navigate.emit((answer as {project:string}).project);
      }else{
        this.data.set(answer as Board);this.editing.set(false);this.linked.set(undefined);
      }
    }catch(e){this.error.set(String(e));}
    finally{this.loading.set(false);}
  }
  edit(b:Board){
    this.mode=b.mode;this.items=b.pending.map(item=>({...item}));
    this.editing.set(true);
  }
  add(){
    this.items.push({milestone:this.items.at(-1)?.milestone||'',request:''});
  }
  move(index:number,offset:number){
    const [item]=this.items.splice(index,1);
    this.items.splice(index+offset,0,item);
  }
  propose(){
    if(!this.goal.trim())return;
    if(!confirm('Send only the goal below to '+this.model()+' through OpenCode? This can incur charges. The proposed items replace the unsaved list for review. Saved items stay unchanged until you save.\n\n'+this.goal))return;
    void this.load({action:'propose_roadmap',model:this.model(),approved:true,goal:this.goal});
  }
  save(){
    if(!this.items.length&&this.data()?.pending.length&&!confirm('Remove all upcoming roadmap items?'))return;
    void this.load({action:'save_roadmap',items:this.items,mode:this.mode});
  }
  transition(action:'advance_roadmap'|'release_roadmap'){
    const {mission,revision,job}=this.data()!.active!;
    if(action==='release_roadmap'&&!confirm('Unlink the unsuccessful mission? Its history stays available.'))return;
    void this.load({action,mission,revision,job});
  }
}
