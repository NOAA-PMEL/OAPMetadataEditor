package gov.noaa.pmel.sdig.client.oracles;

import com.google.gwt.core.client.GWT;
import com.google.gwt.user.client.ui.SuggestOracle;
import gov.noaa.pmel.sdig.shared.bean.NceiSuggestion;
import gov.noaa.pmel.sdig.shared.bean.SuggestQuery;
import org.fusesource.restygwt.client.*;

import javax.ws.rs.POST;
import java.util.List;

/**
 * Created by rhs on 6/8/17.
 */
public class Co2InstrumentSuggestOracle extends SuggestOracle {
    public interface Co2InstrumentSuggesionService extends RestService {
        @POST
        public void getInstrumentSuggestions(SuggestQuery query, MethodCallback<List<NceiSuggestion>> suggestions);
    }

    Resource co2SuggestResource = new Resource("oracle/co2_instrument");
    Co2InstrumentSuggesionService co2SuggesionService = GWT.create(Co2InstrumentSuggesionService.class);

    Callback callback;
    Request request;

    public Co2InstrumentSuggestOracle() {
        super();
        ((RestServiceProxy) co2SuggesionService).setResource(co2SuggestResource);
    }

    @Override
    public void requestDefaultSuggestions(Request request, Callback callback) {
        this.callback = callback;
        this.request = request;
        SuggestQuery query = new SuggestQuery();
        query.setQuery("");
        co2SuggesionService.getInstrumentSuggestions(query, processSuggestions);
    }
    @Override
    public void requestSuggestions(Request request, Callback callback) {
        this.callback = callback;
        this.request = request;
        SuggestQuery query = new SuggestQuery();
        query.setQuery(request.getQuery().toLowerCase());
        co2SuggesionService.getInstrumentSuggestions(query, processSuggestions);
    }

    MethodCallback<List<NceiSuggestion>> processSuggestions = new MethodCallback<List<NceiSuggestion>>() {
        @Override
        public void onFailure(Method method, Throwable throwable) {

        }
        @Override
        public void onSuccess(Method method, List<NceiSuggestion> suggestions) {
            Response response= new Response();
            response.setSuggestions(suggestions);
            callback.onSuggestionsReady(request, response);
        }
    };
}
