// One complete game per thread. Both sides decide before damage resolves.
constexpr int S=TEAM_SIZE, TOTAL=2*S;
__device__ int roleOf(int slot) {
    return S==3 ? slot : (slot<6 ? 0 : (slot<12 ? 1 : 2));
}
constexpr int N=96, LANES=5, W=24;
struct Tank { float hp, speed, reload, alpha, armor, pen; };
struct Unit { float hp, cd, metres; int lane, node, fired, reverse; };

__device__ float roll(unsigned &s) {
    s ^= s<<13; s ^= s>>17; s ^= s<<5;
    return (s>>8)*(1.f/16777216.f);
}

// Three reference tactics: spread, rush banana, random. Evolved teams
// choose a route per role, with preferences for short or occupied lanes.
__device__ int deploy(const float *w, int mode, int role, int side, const float *length,
                      int *used, float random) {
    int lane=0;
    float best=-1e9f;
    for (int k=0;k<LANES;k++) {
        if ((role==0 && k==0) || (role==2 && k==3)) continue;
        float score=w[role*5+k]+w[15]*used[k]+w[16]*length[side*5+k]/1000;
        if (mode==0) score=-abs(k-(3-role));
        if (mode==1) score=-abs(k-3);
        if (mode==2) score=-abs(k-int(random*5));
        if (score>best) { best=score; lane=k; }
    }
    used[lane]++;
    return side*LANES+lane;
}

extern "C" __global__ void team(const Tank *fleet, const float *length, const float *range,
                               const float *weights, const int *modes, float *out,
                               int count, int batch, unsigned seed, int pool, int fixed, int captureMode) {
    int id=blockIdx.x*blockDim.x+threadIdx.x;
    if (id>=count*batch) return;
    int row=id/batch, scenario=id%batch;
    int side=scenario%2, pair=scenario/2;
    unsigned s=seed+2654435761u*pair;
    if (!s) s=1;
    bool capture=captureMode==2 ? (pair%2==0) : captureMode!=0;
    int rival=fixed<4 ? fixed : (pair/2)%(3+pool);
    int types[2]={modes[row], rival<3 ? rival : -1};
    const float *pol[2]={weights+row*W, weights+(rival<3 ? 0 : count+rival-3)*W};
    Tank tanks[S];
    for(int k=0;k<S;k++) tanks[k]=fleet[2*roleOf(k)+int(roll(s)*2)];
    Unit a[TOTAL];
    for(int t=0;t<2;t++) {
        int used[5]={};
        for(int k=0;k<S;k++) {
            int lane=deploy(pol[t],types[t],roleOf(k),side^t,length,used,roll(s));
            a[t*S+k]={tanks[k].hp,0,roll(s)*8,lane,0,0};
        }
    }
    float cap[2]={}, dealt=0, taken=0, progress=0;
    int result=0, captured=0, tick=0, first=120, focusShots=0;
    for(;tick<120;tick++) {
        float damage[TOTAL]={}, drive[TOTAL]={};
        int aimed[TOTAL]={};
        for(int i=0;i<TOTAL;i++) {
            Unit &u=a[i];
            int pos=int(u.metres*(N-1)/length[u.lane]+.5f);
            u.node=u.lane*N+min(N-1,max(0,pos));
        }
        for(int i=0;i<TOTAL;i++) {
            float aim=roll(s), power=roll(s), scatter=roll(s);
            Unit &u=a[i];
            if(u.hp<=0) continue;
            int t=i/S, slot=i%S, enemy=(1-t)*S;
            const Tank &tank=tanks[slot];
            const float *w=pol[t];
            bool learned=types[t]<0;
            u.cd=fmaxf(0,u.cd-2);
            int target=-1, visible=0;
            float best=-1e9f, dist=0;
            for(int j=enemy;j<enemy+S;j++) {
                if(a[j].hp<=0) continue;
                float r=range[u.node*N*10+a[j].node];
                if(r<0) continue;
                visible++;
                float score=learned ? w[17]*(1-a[j].hp/tanks[j%S].hp)
                    +w[18]*(r/400)+w[19]*float(a[j].hp<=tank.alpha) : -r;
                if(score>best) { best=score; target=j; dist=r; }
            }
            // Sweep the route again after reaching its far end in elimination mode.
            if(!capture) {
                if(u.metres>=length[u.lane]-1) u.reverse=1;
                if(u.metres<=1) u.reverse=0;
            }
            float move=u.reverse ? -1 : 1;
            if(target>=0) {
                move=0;
                if(learned) {
                    float decision=w[20]+w[21]*u.hp/tank.hp+w[22]*u.cd/tank.reload+w[23]*visible/S;
                    move=decision>.5f ? 1 : (decision<-.5f && u.cd>0 ? -.38f : 0);
                    if(u.reverse) move=-move;
                }
                if(u.cd<=0) {
                    u.cd=tank.reload;
                    u.fired=1;
                    if(!t) {
                        first=min(first,tick);
                        if(aimed[target]++) focusShots++;
                    }
                    float hit=.97f-.0007f*dist-.25f*fabsf(move);
                    float resist=tanks[target%S].armor*1.35f;
                    if(aim<hit && tank.pen*(.75f+.5f*power)>resist)
                        damage[target]+=tank.alpha*(.75f+.5f*scatter);
                }
            }
            // Slow near a teammate in front on the same road.
            for(int j=t*S;j<t*S+S;j++) {
                if(j!=i && a[j].hp>0 && a[j].lane==u.lane &&
                   a[j].metres>u.metres && a[j].metres-u.metres<12 && move>0)
                    { move*=.5f; if(S>3) break; }
            }
            drive[i]=move*tank.speed*1.25f;
        }
        int alive[2]={}, onBase[2]={}, reset[2]={};
        for(int i=0;i<TOTAL;i++) {
            Unit &u=a[i];
            int t=i/S;
            float loss=fminf(u.hp,damage[i]);
            if(t) dealt+=loss; else taken+=loss;
            u.hp-=loss;
            if(u.hp<=0) continue;
            alive[t]++;
            u.metres=fminf(length[u.lane],fmaxf(0,u.metres+drive[i]));
            if(capture && u.metres>=length[u.lane]-18) {
                onBase[t]++;
                if(loss>0) reset[t]=1;
            }
        }
        for(int t=0;t<2;t++)
            cap[t]=reset[t] || !onBase[t] ? 0 : cap[t]+2*min(onBase[t],2);
        bool win=!alive[1] || cap[0]>=90;
        bool lose=!alive[0] || cap[1]>=90;
        if(win || lose) {
            result=int(win)-int(lose);
            captured=result>0 && cap[0]>=90;
            break;
        }
    }
    float hp=0;
    int active=0;
    for(int i=0;i<S;i++) {
        hp+=tanks[i].hp;
        active+=a[i].fired;
        progress+=a[i].metres/length[a[i].lane]/S;
    }
    float *p=out+id*9;
    p[0]=result*2.f-.55f*(result==0)+.7f*(dealt-taken)/hp+.3f*dealt/hp
         +.09f*active*(3.f/S)+.14f*progress-.001f*first;
    p[1]=result>0; p[2]=result<0; p[3]=dealt; p[4]=active; p[5]=captured;
    p[6]=first*2; p[7]=progress; p[8]=focusShots;
}
