// A river intake with a pass-by flow: each day it takes what it needs, less whatever would leave the reach below the
// pass-by flow. SWAT+ alone can't do this, because the rule depends on flows it hasn't computed when it starts.
//
//     passby <project folder or config.toml> <pass-by flow, m3/s> <demand, m3/s> [<second copy of the project>]
//
// Which day's flow the intake goes by is a choice:
//
//   with a second copy     Today's, as an intake with a live gage. The second copy of the basin runs each day first,
//                          with nothing taken, and gives the day's flow. The intake never leaves the reach below the
//                          pass-by flow. This is for one intake: the copy doesn't know of water taken upstream.
//   without one            Yesterday's, as a permit that sets each day's limit from the day before. A river that drops
//                          overnight can end the day below the pass-by flow. Those days are counted.
//
// SWAT+ can also hold the intake to today's flow itself, for any number of intakes: set
// channel_water__pass-by_volume_flow_rate with the withdrawal every day, and no second copy is needed. This example
// works the rule out in the open, and one of the tests holds the two ways to the same answer.

#include <algorithm>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>

#include <swatplus_bmi.hxx>

int main(int argc, char** argv) {
  if (argc != 4 && argc != 5) {
    std::cerr << "passby <project folder or config.toml> <pass-by flow, m3/s> <demand, m3/s> "
                 "[<second copy of the project>]\n";
    return 2;
  }
  const double pass_by = std::atof(argv[2]), demand = std::atof(argv[3]);
  const bool today = argc == 5;
  const char* outflow = "channel_exit_water_x-section__volume_flow_rate";
  // A set volume out of the reach's outflow, no more than is there. A share of the outflow
  // (channel_water__outflow_taken_fraction) would take more on a rising river.
  const char* withdrawal = "channel_water__withdrawal_volume_flow_rate";
  int reach = 0;   // the first channel
  try {
    if (today && std::filesystem::equivalent(argv[1], argv[4])) {
      std::cerr << "the second copy has to be another folder: each SWAT+ writes its output where it runs\n";
      return 2;
    }
    swatplus_bmi::SwatPlusBmi swat, untouched;
    swat.Initialize(argv[1]);
    if (today) untouched.Initialize(argv[4]);

    double flow = 0, taken = 0, volume = 0, most = 0;
    int days = 0, cut = 0, below = 0;
    while (swat.GetCurrentTime() < swat.GetEndTime()) {
      double natural = flow + taken;   // yesterday's flow, had nothing been taken
      if (today) {
        untouched.Update();
        untouched.GetValueAtIndices(outflow, &natural, &reach, 1);
      }
      double take = std::clamp(natural - pass_by, 0.0, demand);
      if (take < demand) ++cut;
      swat.SetValueAtIndices(withdrawal, &reach, 1, &take);
      swat.Update();
      swat.GetValueAtIndices(outflow, &flow, &reach, 1);
      swat.GetValueAtIndices(withdrawal, &taken, &reach, 1);   // what was really taken
      volume += taken * 86400;
      most = std::max(most, taken);
      if (taken > 0 && flow < pass_by * (1 - 1e-6)) ++below;   // SWAT+ computes in single precision
      ++days;
    }
    swat.Finalize();
    if (today) untouched.Finalize();
    std::cout << days << " days: took " << volume << " m3 of " << demand * 86400 * days << " m3 wanted, at most "
              << most << " m3/s in a day\ncut back on " << cut << " days; " << below
              << " days ended below the pass-by flow with water taken\n";
  } catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
  }
}
