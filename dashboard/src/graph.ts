import {Component, computed, input, model} from '@angular/core';

export interface Task {
  id:string; role?:string; assigned?:string; state:string; tries:number; depends:string[];
  level:number; files:string[]; checks:number;
}

@Component({
  selector:'task-graph',
  templateUrl:'./graph.html'
})
export class TaskGraph {
  tasks = input.required<Task[]>();
  focus = model('');
  selected = computed(()=>this.tasks().find(t=>t.id===this.focus()) || this.tasks()[0]);
  successors = computed(()=>this.tasks().filter(t=>t.depends.includes(this.selected().id)).map(t=>t.id));
  layout = computed(()=>{
    const tasks=this.tasks();
    const columns=Array.from({length:Math.max(...tasks.map(t=>t.level))+1},(_,i)=>tasks.filter(t=>t.level===i));
    const rows=Math.max(...columns.map(c=>c.length));
    const nodes=columns.flatMap((column,i)=>column.map((task,j)=>({
      task, x:16+i*232, y:36+(j+(rows-column.length)/2)*86
    })));
    const edges=nodes.flatMap(node=>node.task.depends.map(parent=>{
      const from=nodes.find(n=>n.task.id===parent)!;
      const x=from.x+168, y=from.y+32, right=node.x, end=node.y+32;
      // Skip-level edges pass above the intervening cards.
      const d=node.task.level-from.task.level===1
        ? 'M'+x+' '+y+' C'+(x+32)+' '+y+' '+(right-32)+' '+end+' '+right+' '+end
        : 'M'+x+' '+y+' h16 V26 H'+(right-16)+' V'+end+' H'+right;
      return {parent, child:node.task.id, d, arrow:'M'+(right-7)+' '+(end-4)+' l6 4 -6 4'};
    }));
    return {nodes,edges,columns:columns.map((_,i)=>i),width:columns.length*232-32,height:rows*86+30};
  });
}
