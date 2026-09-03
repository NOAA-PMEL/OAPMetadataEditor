package gov.noaa.pmel.sdig.client.event;

import com.google.gwt.event.shared.GwtEvent;

/**
 * Created by rhs on 3/1/17.
 */
public class Search extends GwtEvent<SearchHandler> {

    String type;
    String fromSection;

    public Search(String type, String from) {
        this.type = type;
        this.fromSection = from;
    }

    public String getType() {
        return type;
    }
    public String getFromSection() {
        return fromSection;
    }
    public static Type<SearchHandler> TYPE = new Type<SearchHandler>();

    public Type<SearchHandler> getAssociatedType() {
        return TYPE;
    }

    protected void dispatch(SearchHandler handler) { handler.onSearch(this); }
}
