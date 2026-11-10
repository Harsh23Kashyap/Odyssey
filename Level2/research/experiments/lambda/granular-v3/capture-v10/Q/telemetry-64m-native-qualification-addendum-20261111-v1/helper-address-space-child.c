#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <unistd.h>
int main(void){
 struct rlimit r={0}; if(getrlimit(RLIMIT_AS,&r)!=0)return 10;
 size_t request=50u*1024u*1024u;
 void *p=mmap(NULL,request,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
 int denied=(p==MAP_FAILED)&&(errno==ENOMEM);
 if(p!=MAP_FAILED)munmap(p,request);
 printf("{\"status\":\"%s\",\"rlimit_as_soft_bytes\":%llu,\"rlimit_as_hard_bytes\":%llu,\"mmap_request_bytes\":%zu,\"mmap_denied_enomem\":%s,\"scope\":\"exact static launcher plus disposable child, not production helper\"}\n",denied?"PASS_COMPONENT_ONLY":"FAIL",(unsigned long long)r.rlim_cur,(unsigned long long)r.rlim_max,request,denied?"true":"false");
 return (denied&&r.rlim_cur==40u*1024u*1024u&&r.rlim_max==40u*1024u*1024u)?0:11;
}
