// One thread plays a complete simultaneous duel. Units: seconds, metres, degrees.
struct Tank {
    float hp, front, side, slope, pike, turn, forward, reverse, reload, alpha, nearPen, farPen;
};
struct State { float hp, cooldown, angle, exposure, blocks, hits, shots; };
struct Move { float angle, exposure; };

__device__ float random01(unsigned &seed) {
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    return (seed >> 8) * (1.f / 16777216.f);
}

__device__ Move decide(const float *w, int kind, Tank t, State a, State b, float distance, bool cover) {
    // Scripted controls: frontal, previous PPO table for the two profiles, timed peek.
    if (kind >= 0) {
        float angle = kind == 0 || t.pike > 0 ? 0.f : 25.f;
        if (kind == 3) angle = 19.f;
        if (kind == 4) angle = 14.f;
        return {angle, kind == 2 && cover && a.cooldown > 2 ? 0.f : 1.f};
    }
    float x[] = {1.f, a.hp/t.hp, a.cooldown/t.reload, a.angle/40, a.exposure,
                 float(b.exposure > 0), t.pike/30, distance/500, float(cover)};
    float yaw = 0, peek = 0;
    for (int j=0; j<6; ++j) {
        float h = 0;
        for (int k=0; k<9; ++k) h += w[j*9+k]*x[k];
        h += w[66+j]*fminf(t.front/200, 1.5f);
        h += w[72+j]*fminf(t.side/100, 1.5f);
        h += w[78+j]*fminf(t.hp/2000, 1.5f);
        h = tanhf(h);
        yaw += h*w[54+j];
        peek += h*w[60+j];
    }
    return {20.f*(1+tanhf(yaw)), !cover || peek>0 ? 1.f : 0.f};
}

__device__ float move(State &a, Tank t, Move m) {
    float delta = fminf(t.turn, fmaxf(-t.turn, m.angle-a.angle));
    float travel = fminf(t.forward/12, fmaxf(-t.reverse/12, m.exposure-a.exposure));
    a.angle += delta;
    a.exposure = fminf(1, fmaxf(0, a.exposure + travel));
    a.cooldown = fmaxf(0, a.cooldown-1);
    return fabsf(delta)/40 + fabsf(travel);
}

__device__ float fire(State &a, Tank gun, State &b, Tank target, float dist,
                      float motion, unsigned &seed) {
    // Consume a fixed stream per turn even when no shot is possible.
    float aim=random01(seed), pen=random01(seed), damage=random01(seed), plate=random01(seed);
    float impact = fabsf(b.angle + 12*random01(seed)-6);
    float slope = target.slope + 10*random01(seed)-5;
    if (a.cooldown>0 || a.exposure<0.7f || b.exposure<0.08f) return 0;
    a.shots++;
    a.cooldown = gun.reload;
    if (aim > (0.98f-dist*0.00042f-0.18f*motion)*sqrtf(b.exposure)) return 0;
    b.hits++;
    const float rad=0.017453293f;
    bool side = plate < sinf(impact*rad)*0.85f;
    float incidence = side ? 90-impact :
        acosf(cosf(slope*rad)*cosf((impact-target.pike)*rad))/rad;
    float armor = (side ? target.side : target.front)/cosf(fmaxf(0,incidence-5)*rad);
    float power = (gun.nearPen+(gun.farPen-gun.nearPen)*(dist-100)/400)*(0.75f+0.5f*pen);
    if (incidence>=70 || power<armor) {
        b.blocks++;
        return 0;
    }
    return fminf(b.hp,gun.alpha*(0.75f+0.5f*damage));
}

extern "C" __global__ void duel(const Tank *tanks, const float *weights, const int *modes,
                                float *out, int batch, int count, unsigned seed, int rivals, int size, int stride) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=batch*count) return;
    int row=i/batch, scenario=i%batch;
    unsigned rng=seed+scenario*2654435761u;
    if (!rng) rng=1;
    int vehicle=scenario%2;
    Tank ta=tanks[vehicle], tb=tanks[(scenario/2)%2];
    bool cover=(scenario/4)%2;
    if (size>2) {
        // Sorted by HP. Mirror half of each matchup to balance the sides.
        unsigned pair=seed+(scenario/2)*2654435761u;
        int first=int(random01(pair)*size);
        int second=max(0,min(size-1, first+int((random01(pair)-.5f)*size*.42f)));
        vehicle=scenario%2 ? first : second;
        ta=tanks[vehicle];
        tb=tanks[scenario%2 ? second : first];
        ta.slope+=30*random01(rng)-15;
        tb.slope+=30*random01(rng)-15;
        cover=(scenario/2)%2;
    }
    float dist=100+400*random01(rng);
    State a={ta.hp,random01(rng)*ta.reload,0,1}, b={tb.hp,random01(rng)*tb.reload,0,1};
    int rival=(scenario/8)%(4+rivals);
    int opponent=rival<4 ? rival : -1;
    const float *other=weights+(rival<4 ? 0 : count+rival-4)*84;
    int ticks=0, hidden=0, missedWindow=0;
    for (;ticks<120 && a.hp>0 && b.hp>0; ++ticks) {
        Move ma=decide(weights+row*84,modes[row],ta,a,b,dist,cover);
        Move mb=decide(other,opponent,tb,b,a,dist,cover);
        float da=move(a,ta,ma), db=move(b,tb,mb);
        hidden += int(a.exposure < 0.08f);
        // Allow approach time and tactical withdrawal against a loaded gun.
        missedWindow += int(a.cooldown<=0 && b.exposure>=0.7f && b.cooldown>2 && a.exposure<0.7f);
        float dealt=fire(a,ta,b,tb,dist,da,rng);
        float taken=fire(b,tb,a,ta,dist,db,rng);
        a.hp-=taken;
        b.hp-=dealt;
    }
    int result=int(b.hp<=0)-int(a.hp<=0);
    float fraction=a.hp/ta.hp-b.hp/tb.hp;
    float *p=out+i*stride;
    p[0]=result+0.4f*fraction+0.06f*fminf(2,a.blocks*tb.alpha/390)-0.001f*ticks
         -0.25f*float(a.shots==0)-0.45f*float(a.hp>0 && b.hp>0);
    p[1]=result>0; p[2]=result<0; p[3]=a.blocks; p[4]=a.hits;
    p[5]=a.shots; p[6]=tb.hp-b.hp; p[7]=float(hidden)/ticks;
    if (stride==14) {
        p[8]=vehicle; p[9]=1-a.hp/ta.hp; p[10]=1-b.hp/tb.hp;
        p[11]=missedWindow; p[12]=a.blocks*tb.alpha; p[13]=ticks;
    }
}
