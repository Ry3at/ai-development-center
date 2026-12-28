import {Component, ElementRef, input, output, signal, viewChild, OnDestroy} from '@angular/core';

export interface Bundle {script:string; css:string; backend:string}
export interface AppRequest {method:string;path:string;body:unknown}
export interface AppResponse {status:number;text:string}

@Component({
  selector:'web-preview',
  host:{'(window:message)':'connect($event)'},
  template:`
    <div class="web-app">
      <div class="between">
        <strong>Application preview</strong>
        <div class="actions">
          <small>{{bundle().backend||'Frontend only'}}</small>
          <button (click)="stop.emit()">Stop preview</button>
        </div>
      </div>
      <iframe #frame title="Running application" sandbox="allow-scripts" referrerpolicy="no-referrer"
        src="/app-frame" (load)="navigation()"></iframe>
      <p role="status" [class.problem]="failed()">{{status()}}</p>
      @if(count()){<small>{{count()}} / 50 local requests · Restart the preview to reset the limit.</small>}
    </div>
  `
})
export class WebPreview implements OnDestroy {
  bundle=input.required<Bundle>();
  send=input.required<(options:AppRequest)=>Promise<AppResponse>>();
  stop=output<void>();
  frame=viewChild<ElementRef<HTMLIFrameElement>>('frame');
  status=signal('Starting the application…');
  count=signal(0);
  failed=signal(false);
  private port?:MessagePort;
  private loaded=false;
  private queue=Promise.resolve();
  private timer=window.setTimeout(()=>this.fail('The application did not start. Stop and try again.'),15000);

  ngOnDestroy(){
    clearTimeout(this.timer);
    this.port?.close();
    this.port=undefined;
  }
  navigation(){
    if(this.loaded)this.stop.emit();
    this.loaded=true;
  }
  fail(message:string){
    this.failed.set(true);
    this.status.set(message);
  }
  connect(event:MessageEvent){
    const frame=this.frame()?.nativeElement;
    if(!frame||this.port||event.source!==frame.contentWindow||event.origin!=='null'||
       event.data!=='aidc-preview-ready'||event.ports.length!==1)return;
    const port=this.port=event.ports[0];
    const {script,css,backend}=this.bundle();
    port.onmessage=({data})=>{
      if(!data||this.port!==port)return;
      if(data.type==='loaded'){
        clearTimeout(this.timer);
        if(!this.failed()&&!this.count())this.status.set('Running');
      }else if(data.type==='fault'){
        this.fail('Application error. Check the code and selected API module.');
      }else if(data.type==='request'&&backend&&Number.isSafeInteger(data.id)){
        if(this.count()>=50){
          this.fail('Request limit reached. Stop and launch the preview again.');
          port.close();
          return;
        }
        this.count.update(n=>n+1);
        // Application messages never choose the service, workspace action, job or file.
        this.queue=this.queue.then(async()=>{
          if(this.port!==port)return;
          try{
            const {method,path,body}=data.options;
            if(typeof method!=='string'||typeof path!=='string'||!path.startsWith('/')||
               path.startsWith('//')||path.length>1024||JSON.stringify(body).length>8192)
              throw Error('Unsupported request');
            this.status.set(method+' · Waiting for local API…');
            const result=await this.send()({method,path,body});
            this.failed.set(result.status>=400);
            this.status.set(method+' · HTTP '+result.status);
            port.postMessage({id:data.id,...result});
          }catch(e){
            this.fail(String(e));
            port.postMessage({id:data.id,error:'Local request failed'});
          }
        });
      }
    };
    port.postMessage({script,css,connected:!!backend});
  }
}
