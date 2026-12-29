import {Component, computed, input} from '@angular/core';

// Keep the original patch (including headers and whitespace) available for review and copying.
@Component({
  selector:'change-diff',
  template:`
    <div class="between diff-summary">
      <strong>{{patch().files}} {{patch().files===1?'file':'files'}}</strong>
      <span><b class="added">+{{patch().added}}</b> <b class="removed">−{{patch().removed}}</b></span>
    </div>
    <pre class="result" tabindex="0" aria-label="Unified diff">@for(block of patch().blocks;track $index){<span [class]="block.kind">{{block.text}}</span>}</pre>
  `
})
export class ChangeDiff {
  text=input.required<string>();
  patch=computed(()=>{
    const text=this.text();
    const blocks:{kind:string;text:string}[]=[];
    let files=0,added=0,removed=0,inHunk=false;
    for(const line of text.match(/[^\n]*\n|[^\n]+$/g)||[]){
      let kind='';
      if(line.startsWith('diff --git ')){files++;inHunk=false;kind='file';}
      else if(line.startsWith('@@ ')){inHunk=true;kind='hunk';}
      else if(inHunk&&line.startsWith('+')){added++;kind='added';}
      else if(inHunk&&line.startsWith('-')){removed++;kind='removed';}
      const last=blocks.at(-1);
      if(blocks.length>=5000)kind='';
      if(last&&last.kind===kind)last.text+=line;
      else blocks.push({kind,text:line});
    }
    return {files,added,removed,blocks};
  });
}
