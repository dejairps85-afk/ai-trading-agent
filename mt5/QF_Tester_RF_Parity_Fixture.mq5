// Stage A: native RF traversal fixture ONLY, no MT5 historical inputs yet.
// Reference: scripts/qf_mt5_calibration_shadow.py (_predict), commit 6a10d3d3.
#property strict
struct QfNode {
   int feature;       // -1 for leaf
   int left;
   int right;
   double threshold;
   double n0;
   double n1;
};
bool QfProbability(const QfNode &nodes[],const int &offsets[],
                   const double &features[],double &p)
{
   p=-1.0;
   const int n=ArraySize(nodes), nt=ArraySize(offsets)-1, nf=ArraySize(features);
   if(n<1 || nt<1 || nf<1 || offsets[0]!=0 || offsets[nt]!=n)
      return false;
   float x[];
   if(ArrayResize(x,nf)!=nf) return false;
   for(int k=0;k<nf;k++){
      if(!MathIsValidNumber(features[k])) return false;
      x[k]=(float)features[k];
      if(!MathIsValidNumber((double)x[k])) return false;
   }
   double sum=0.0;
   for(int t=0;t<nt;t++){
      int a=offsets[t], b=offsets[t+1], i=a;
      if(a<0 || b<=a || b>n) return false;
      bool resolved=false;
      for(int step=0;step<b-a;step++){
         if(i<a || i>=b) return false;
         int f=nodes[i].feature;
         if(f==-1){
            double c0=nodes[i].n0, c1=nodes[i].n1, den=c0+c1;
            if(!MathIsValidNumber(den)||c0<0||c1<0||den<=0) return false;
            sum+=c1/den;
            resolved=true;
            break;
         }
         if(f<0||f>=nf||!MathIsValidNumber(nodes[i].threshold)) return false;
         // The serialized child indices are absolute; tree offsets bound traversal.
         i=((double)x[f]<=nodes[i].threshold)?nodes[i].left:nodes[i].right;
      }
      if(!resolved) return false;
   }
   p=sum/nt;
   return true;
}
int QfFixture()
{
   QfNode nodes[4];
   nodes[0].feature=0; nodes[0].left=1; nodes[0].right=2; nodes[0].threshold=1.0;
   nodes[1].feature=-1; nodes[1].n0=3.0; nodes[1].n1=1.0;
   nodes[2].feature=-1; nodes[2].n0=1.0; nodes[2].n1=3.0;
   nodes[3].feature=-1; nodes[3].n0=2.0; nodes[3].n1=2.0;
   int offsets[3]={0,3,4};
   double features[1],p;
   int failed=0;
   features[0]=1.0;
   if(!QfProbability(nodes,offsets,features,p)||p!=0.375) failed++;
   features[0]=1.00000001; // rounds to 1.0 at binary32 before comparison
   if(!QfProbability(nodes,offsets,features,p)||p!=0.375) failed++;
   features[0]=1.0000002;
   if(!QfProbability(nodes,offsets,features,p)||p!=0.625) failed++;
   nodes[0].right=0; // cycle
   if(QfProbability(nodes,offsets,features,p)) failed++;
   nodes[0].right=3; // outside first tree
   if(QfProbability(nodes,offsets,features,p)) failed++;
   nodes[0].right=2; nodes[2].n0=0.0; nodes[2].n1=0.0;
   if(QfProbability(nodes,offsets,features,p)) failed++;
   return failed;
}
int OnInit()
{
   if(!MQLInfoInteger(MQL_TESTER)) return INIT_FAILED;
   int failed=QfFixture();
   PrintFormat("QF_RF_PARITY_FIXTURE tests=6 failed=%d actual_models=0 orders=0",failed);
   if(failed!=0) return INIT_FAILED;
   return INIT_SUCCEEDED;
}
void OnTick() {} // No operations. Live input and real models are not wired.
